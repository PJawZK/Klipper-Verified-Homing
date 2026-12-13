"""Run Klippy transport methods against injected hardware-free boundaries."""

import inspect
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, sys.argv.pop(1) + "/klippy")
import mcu
import serialhdl
from extras import tmc_uart
NATIVE_UART = "--native-uart" in sys.argv
if NATIVE_UART:
    sys.argv.remove("--native-uart")


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.dispatch = mcu.TriggerDispatch.__new__(mcu.TriggerDispatch)
        self.dispatch._mcu = Mock()
        self.dispatch._mcu.get_printer().get_reactor().monotonic.return_value = 10.
        self.dispatch._trdispatch = object()
        self.syncs = self.dispatch._trsyncs = [Mock() for _ in range(3)]
        self.dispatch._started = []
        for sync in self.syncs:
            sync.stop.return_value = mcu.MCU_trsync.REASON_HOST_REQUEST
        ffi = patch.object(mcu.chelper, "get_ffi", return_value=(Mock(), Mock()))
        ffi.start()
        self.addCleanup(ffi.stop)

    def test_partial_start_attempts_every_participating_stop(self):
        self.syncs[1].start.side_effect = TimeoutError("lost arm")
        with self.assertRaisesRegex(TimeoutError, "lost arm"):
            self.dispatch.start(10.)
        self.dispatch.stop()
        for sync in self.syncs[:2]:
            sync.stop.assert_called_once()
        self.syncs[2].start.assert_not_called()
        self.syncs[2].stop.assert_not_called()
        self.dispatch.stop()
        self.syncs[0].stop.assert_called_once()

    def test_stop_continues_after_disconnect(self):
        self.dispatch.start(10.)
        self.syncs[0].stop.side_effect = OSError("disconnect")
        with self.assertLogs(level="ERROR"):
            with self.assertRaisesRegex(OSError, "disconnect"):
                self.dispatch.stop()
        for sync in self.syncs:
            sync.stop.assert_called_once()
        if hasattr(self.dispatch, "stop_results"):
            self.assertEqual(self.dispatch.stop_results[0][2], "disconnect")
            self.assertEqual(len(self.dispatch.stop_results), 3)

    def test_cancel_attempts_stop_even_when_disable_ack_is_lost(self):
        stop = mcu.MCU_endstop.__new__(mcu.MCU_endstop)
        stop._home_state = "armed"
        stop._oid = 1
        stop._mcu = Mock()
        stop._mcu.is_fileoutput.return_value = False
        stop._mcu.get_printer().get_reactor().monotonic.return_value = 10.
        stop._home_cmd = Mock()
        stop._home_cmd.send_wait_ack.side_effect = TimeoutError("lost disable ack")
        stop._dispatch = self.dispatch
        self.dispatch.start(10.)
        with self.assertRaisesRegex(TimeoutError, "lost disable ack"):
            stop.home_cancel()
        for sync in self.syncs:
            sync.stop.assert_called_once()

    def test_serial_ack_and_disconnect_propagate(self):
        transport = serialhdl.SerialReader.__new__(serialhdl.SerialReader)
        transport.can_wait_acks = True
        transport.last_notify_id = 0
        transport.connection_epoch = 0
        transport.reactor = Mock()
        transport.pending_notifications = {}
        transport.serialqueue = object()
        transport.ffi_lib = Mock()
        transport.reactor.monotonic.return_value = 10.
        transport._error = Mock(side_effect=OSError("closed"))
        complete = transport.reactor.completion.return_value
        complete.wait.side_effect = [{"#receive_time": 1.}, None]
        self.assertEqual(transport.raw_send_wait_ack(b"x", 0, 0, None)["#receive_time"], 1.)
        with self.assertRaisesRegex(OSError, "closed"):
            transport.raw_send_wait_ack(b"x", 0, 0, None)
        self.assertEqual(transport.ffi_lib.serialqueue_send.call_count, 2)

    @unittest.skipUnless(hasattr(serialhdl.SerialReader, "_notify_ack"), "pre-deadline pin")
    def test_deadline_retires_notification_and_late_ack_is_ignored(self):
        transport = serialhdl.SerialReader.__new__(serialhdl.SerialReader)
        transport.can_wait_acks = True
        transport.last_notify_id = 0
        transport.connection_epoch = 0
        transport.reactor = Mock()
        transport.pending_notifications = {}
        transport.serialqueue = object()
        transport.ffi_lib = Mock()
        transport.reactor.monotonic.return_value = 10.
        transport._error = Mock(side_effect=TimeoutError("deadline"))
        transport.reactor.completion.return_value.wait.side_effect = lambda until, expired: expired
        with self.assertRaisesRegex(TimeoutError, "deadline"):
            transport.raw_send_wait_ack(b"x", 0, 0, None, deadline=12.)
        self.assertFalse(transport.pending_notifications)
        newer = Mock()
        transport.pending_notifications[2] = newer
        transport._notify_ack(1, {})
        transport.reactor.async_complete.assert_not_called()
        transport._notify_ack(2, {"#receive_time": 13.})
        transport.reactor.async_complete.assert_called_once_with(newer, {"#receive_time": 13.})
        transport.reactor.completion.return_value.wait.side_effect = None
        transport.reactor.completion.return_value.wait.return_value = {"#receive_time": 13.}
        with self.assertRaisesRegex(TimeoutError, "deadline"):
            transport.raw_send_wait_ack(b"x", 0, 0, None, deadline=12.)
        self.assertFalse(transport.pending_notifications)


    @unittest.skipUnless(hasattr(serialhdl.SerialRetryCommand, "get_response_once"), "pre-deadline pin")
    def test_failed_bounded_query_unregisters_handler(self):
        transport = Mock()
        transport.get_reactor().monotonic.return_value = 10.
        query = serialhdl.SerialRetryCommand(transport, "trsync_state", 2)
        transport.raw_send_wait_ack.side_effect = TimeoutError("query deadline")
        with self.assertRaisesRegex(TimeoutError, "query deadline"):
            query.get_response_once(b"x", None, 12.)
        transport.raw_send_wait_ack.assert_called_once_with(b"x", 0, 0, None, 12.)
        transport.register_response.assert_called_with(None, "trsync_state", 2)

    def test_uart_ifcnt_is_acknowledgement_and_missing_increment_fails(self):
        driver = tmc_uart.MCU_TMC_uart.__new__(tmc_uart.MCU_TMC_uart)
        driver.name = "fixture"
        driver.name_to_reg = {"GCONF": 0}
        driver.printer = Mock()
        driver.printer.get_start_args.return_value = {}
        driver.printer.command_error = ValueError
        driver.ifcnt = 255
        driver.instance_id = driver.addr = 0
        driver.mutex = unittest.mock.MagicMock()
        driver.mcu_uart = Mock()
        # The legacy helper returns an integer, current returns a mapping.
        wrapped = hasattr(driver, "get_register_raw")
        driver._do_get_register = Mock(return_value={"data": 0} if wrapped else 0)
        driver.set_register("GCONF", 16)
        driver.mcu_uart.reg_write.assert_called_once()
        with self.assertRaisesRegex(ValueError, "Unable to write"):
            driver.set_register("GCONF", 16)
        self.assertEqual(driver.mcu_uart.reg_write.call_count, 6)

    def test_uart_readback_is_separate_from_write_ack(self):
        driver = tmc_uart.MCU_TMC_uart.__new__(tmc_uart.MCU_TMC_uart)
        driver.mutex = unittest.mock.MagicMock()
        value = {"data": 17} if hasattr(driver, "get_register_raw") else 17
        driver._do_get_register = Mock(side_effect=[value, TimeoutError("readback unavailable")])
        self.assertEqual(driver.get_register("GCONF"), 17)
        with self.assertRaisesRegex(TimeoutError, "readback unavailable"):
            driver.get_register("GCONF")


@unittest.skipUnless(hasattr(tmc_uart.MCU_TMC_uart, "write_homing_register"), "older transport pin")
class HomingUARTTests(unittest.TestCase):
    def setUp(self):
        self.driver = tmc_uart.MCU_TMC_uart.__new__(tmc_uart.MCU_TMC_uart)
        self.driver.printer = Mock()
        self.driver.printer.get_start_args.return_value = {}
        self.driver.printer._artsy_y_observation = None
        self.driver.printer.command_error = ValueError
        self.driver.mutex = unittest.mock.MagicMock()
        self.driver.mutex.test.return_value = False
        self.driver.mcu_uart = Mock(homing_unconfirmed=False)
        self.driver.instance_id = self.driver.addr = 0
        self.driver.name_to_reg = {"IFCNT": 2, "GCONF": 0, "TPWMTHRS": 19}
        self.driver._homing_read = Mock()

    @unittest.skipUnless(NATIVE_UART, "requires native patch")
    def test_native_current_contention(self):
        import runpy
        from pathlib import Path
        prepare = runpy.run_path(str(Path(__file__).resolve().parents[2]
                                     / "scripts/artsy_phase4a_observer.py"))["prepare_current"]
        uart = self.driver
        uart.printer._kvh_command_active = True
        reactor = uart.printer.get_reactor()
        reactor.monotonic.side_effect = [10., 10.1, 10.11, 12., 12.01]
        uart.mutex.test.side_effect = [False, True, False, True, False]
        uart._homing_read.side_effect = [0, 254, 255, 255, 0]
        uart.name_to_reg["IHOLD_IRUN"] = 16
        fields = Mock(registers={"CHOPCONF": 0, "IHOLD_IRUN": 123},
                      all_fields={"CHOPCONF": {"vsense": 1}})
        fields.get_field.return_value = 0
        fields.set_field.side_effect = [0, 42, 42]
        uart.get_fields = lambda: fields
        driver, move = Mock(mcu_tmc=uart), Mock()
        helper = Mock()
        driver.get_status.__self__ = Mock(current_helper=helper)
        helper._calc_current.return_value = (0, 1, 2)
        helper.get_current.return_value = (1, 2)
        move.preparation_deadline.return_value = 11.
        move.cleanup_deadline.return_value = 13.
        report = []
        prepare(driver, move, report)
        move.add_cleanup.call_args.args[0]()
        call = unittest.mock.call
        self.assertEqual(uart.mcu_uart.reg_write.call_args_list,
                         [call(0, 0, 16, 42, deadline=11.), call(0, 0, 16, 123, deadline=13.)])
        self.assertEqual(fields.registers["IHOLD_IRUN"], 123)
        self.assertEqual(reactor.pause.call_count, 2)
        self.assertEqual([row[1] for row in report], ["prepare", "restore"])

    @unittest.skipUnless(NATIVE_UART, "requires native patch")
    def test_native_contention_timeout_and_quarantine(self):
        uart = self.driver
        uart.printer._kvh_command_active = True
        uart.mutex.test.return_value = True
        reactor = uart.printer.get_reactor()
        reactor.monotonic.side_effect = [11.999, 12.]
        with self.assertRaisesRegex(ValueError, "deadline expired"):
            uart.write_homing_register("GCONF", 4, 12.)
        reactor.pause.assert_called_once_with(12.)
        uart.mcu_uart.homing_unconfirmed = True
        with self.assertRaisesRegex(ValueError, "response unconfirmed"):
            uart.write_homing_register("GCONF", 4, 13.)
        uart.mutex.__enter__.assert_not_called()
        uart.mcu_uart.reg_write.assert_not_called()


    @unittest.skipUnless(NATIVE_UART, "requires native patch")
    def test_motion_and_multiple_cleanup_failures(self):
        import gc
        import runpy
        from pathlib import Path
        from extras.homing import HomingMove
        extra = runpy.run_path(str(Path(__file__).resolve().parents[2]
                                   / "extras/verified_homing.py"))["VerifiedHoming"]
        for shutdown in (False, True):
            host = Mock(command_error=ValueError)
            host.is_shutdown.return_value = False
            host.invoke_shutdown.side_effect = lambda msg: setattr(host.is_shutdown, "return_value", True)
            vh = extra.__new__(extra)
            vh.printer, vh.homing_current, vh.save_eligible = host, None, set()
            vh._release_parameters = Mock(return_value=(5., 20., 1.))
            host.lookup_object.return_value.get_kinematics.return_value.rails = [Mock(), Mock()]
            move = HomingMove(host, [], toolhead=Mock())
            endstop = Mock()
            endstop.home_cancel.side_effect = ValueError("disable timeout")
            move._armed_endstops.append(endstop)
            cleanup = Mock(side_effect=ValueError("restore timeout"))
            move.add_cleanup(cleanup)
            move._homing_move = Mock(side_effect=ValueError("primary motion fault"))

            def observe(printer, token, report, *args, **kwargs):
                leg = dict(errors=[], homing_uart=[("restore", "TPWMTHRS", "unconfirmed")])
                report.update(stage="second", legs=[leg], safe_to_rollback=False)
                move.verified_errors = leg["errors"]
                gc.collect(2)
                if shutdown:
                    vh._mcu_shutdown("MCU shutdown", dict(mcu="mcu", reason="Timer too close"))
                move.homing_move([1, 0, 0], 75)

            callbacks = list(gc.callbacks)
            with patch.dict(sys.modules, kvh_pair_engine=Mock(observe_pair=observe)), self.assertLogs():
                with self.assertRaisesRegex(ValueError, "Verified X failed"):
                    vh._run_pair(Mock(error=ValueError), "x", 0, Mock(), learning=True)
            self.assertEqual(gc.callbacks, callbacks)
            self.assertIn("end", vh.last["generation2"])
            self.assertIn("Timer too close" if shutdown else "primary motion fault", vh.last["reason"])
            self.assertIn("disable timeout", vh.last["secondary"])
            self.assertIn("restore timeout", vh.last["secondary"])
            self.assertIn("TPWMTHRS", vh.last["driver_restoration"])
            self.assertTrue(vh.last["shutdown"])
            self.assertFalse(vh.last["reference_valid"])
            self.assertFalse(host._kvh_command_active)
            endstop.home_cancel.assert_called_once()
            cleanup.assert_called_once()

    def test_busy_uart_does_not_wait_or_send(self):
        self.driver.mutex.test.return_value = True
        with self.assertRaisesRegex(ValueError, "bus is busy"):
            self.driver.write_homing_register("GCONF", 4, 12., 4)
        self.driver._homing_read.assert_not_called()
        self.driver.mcu_uart.reg_write.assert_not_called()
        self.driver.mutex.__enter__.assert_not_called()

    @unittest.skipUnless(hasattr(tmc_uart.MCU_TMC_uart, "_await_observer_homing_bus"),
                         "dedicated Artsy observer patch not applied")
    def test_observer_waits_for_an_inflight_operation_without_replaying_writes(self):
        self.driver.printer._artsy_y_observation = object()
        reactor = self.driver.printer.get_reactor()
        reactor.monotonic.side_effect = [11., 11.02]
        self.driver.mutex.test.side_effect = [True, False]
        self.driver._homing_read.side_effect = [7, 8]
        self.assertEqual(self.driver.write_homing_register("TPWMTHRS", 0, 12.),
                         "write_acknowledged")
        reactor.pause.assert_called_once_with(11.01)
        self.driver.mcu_uart.reg_write.assert_called_once_with(0, 0, 19, 0, deadline=12.)

    @unittest.skipUnless(hasattr(tmc_uart.MCU_TMC_uart, "_await_observer_homing_bus"),
                         "dedicated Artsy observer patch not applied")
    def test_observer_can_never_send_after_busy_uart_or_quarantine(self):
        self.driver.printer._artsy_y_observation = object()
        reactor = self.driver.printer.get_reactor()
        reactor.monotonic.side_effect = [11.999, 12.]
        self.driver.mutex.test.return_value = True
        with self.assertRaisesRegex(ValueError, "admission deadline expired"):
            self.driver.write_homing_register("TPWMTHRS", 0, 12.)
        reactor.pause.assert_called_once_with(12.)
        self.assertFalse(self.driver.mcu_uart.homing_unconfirmed)
        self.driver.mcu_uart.homing_unconfirmed = True
        with self.assertRaisesRegex(ValueError, "response unconfirmed"):
            self.driver.read_homing_register("GCONF", 15.)
        self.driver._homing_read.assert_not_called()
        self.driver.mcu_uart.reg_write.assert_not_called()

    def test_bitbang_read_and_write_use_bounded_query(self):
        bus = tmc_uart.MCU_TMC_uart_bitbang.__new__(tmc_uart.MCU_TMC_uart_bitbang)
        bus.analog_mux = None
        bus.oid = 3
        bus._encode_read = Mock(return_value=b"read")
        bus._encode_write = Mock(return_value=b"write")
        bus._decode_read = Mock(return_value=4)
        bus.tmcuart_send_cmd = Mock()
        bus.tmcuart_send_cmd.send_bounded.return_value = {"read": b"x", "#receive_time": 11.}
        bus.reg_read(0, 0, 0, deadline=12.)
        bus.reg_write(0, 0, 0, 4, deadline=12.)
        self.assertEqual([entry.args for entry in bus.tmcuart_send_cmd.send_bounded.call_args_list],
                         [([3, b"read", 10], 12.), ([3, b"write", 0], 12.)])
        bus.tmcuart_send_cmd.send.assert_not_called()

    def test_masked_readback_ignores_other_fields(self):
        self.driver._homing_read.side_effect = [255, 0, 0x84]
        self.assertEqual(self.driver.write_homing_register("GCONF", 4, 12., 4),
                         "readback_verified")
        self.driver.mcu_uart.reg_write.assert_called_once_with(0, 0, 0, 4, deadline=12.)

    def test_readback_mismatch_leaves_bus_available_for_restore(self):
        self.driver._homing_read.side_effect = [1, 2, 0, 2, 3, 0]
        with self.assertRaisesRegex(ValueError, "readback mismatch"):
            self.driver.write_homing_register("GCONF", 4, 12., 4)
        self.assertFalse(self.driver.mcu_uart.homing_unconfirmed)
        self.assertEqual(self.driver.write_homing_register("GCONF", 0, 12., 4),
                         "readback_verified")

    def test_write_only_register_reports_ack_without_readback(self):
        self.driver._homing_read.side_effect = [7, 8]
        self.assertEqual(self.driver.write_homing_register("TPWMTHRS", 0, 12.),
                         "write_acknowledged")
        self.assertEqual(self.driver._homing_read.call_count, 2)

    def test_lost_ack_quarantines_only_that_bus_without_retry(self):
        self.driver._homing_read.return_value = 7
        self.driver.mcu_uart.reg_write.side_effect = TimeoutError("lost write response")
        with self.assertRaisesRegex(TimeoutError, "lost write"):
            self.driver.write_homing_register("GCONF", 4, 12., 4)
        with self.assertRaisesRegex(ValueError, "response unconfirmed"):
            self.driver.write_homing_register("GCONF", 0, 17., 4)
        self.driver.mcu_uart.reg_write.assert_called_once()

    def test_stop_confirmation_requires_inactive_recognized_response(self):
        sync = mcu.MCU_trsync.__new__(mcu.MCU_trsync)
        sync._mcu = Mock()
        sync._mcu.is_fileoutput.return_value = False
        sync._mcu.get_printer().command_error = ValueError
        sync._trsync_query_cmd = Mock()
        sync._oid = 1
        sync._steppers = [Mock()]
        for active, reason in [(True, 1), (False, 0), (False, 4)]:
            sync._response_trsync = Mock()
            sync._trsync_query_cmd.send_bounded.return_value = {
                "can_trigger": active, "trigger_reason": reason}
            with self.assertRaisesRegex(ValueError, "stop could not be confirmed"):
                sync.stop(12.)
        sync._steppers[0].note_homing_end.assert_not_called()
        sync._response_trsync = Mock()
        sync._trsync_query_cmd.send_bounded.return_value = {
            "can_trigger": False, "trigger_reason": sync.REASON_HOST_REQUEST}
        self.assertEqual(sync.stop(12.), sync.REASON_HOST_REQUEST)
        sync._steppers[0].note_homing_end.assert_called_once_with(12.)

    def test_reset_invalidates_waiting_query_and_delayed_reply(self):
        transport = Mock(connection_epoch=0)
        reactor = transport.get_reactor.return_value
        reactor.monotonic.return_value = 10.
        query = serialhdl.SerialRetryCommand(transport, "trsync_state", 2)
        connect = getattr(mcu, "MCUConnectHelper", mcu.MCU)
        controller = Mock(_is_shutdown=False, _serial=transport)
        def reset_during_ack(*args):
            receive = transport.register_response.call_args.args[0]
            receive({"#sent_time": 9., "#receive_time": 11.})
            connect._handle_starting(controller, {})
            receive({"#sent_time": 10.5, "#receive_time": 11.})
        transport.raw_send_wait_ack.side_effect = reset_during_ack
        reactor.completion.return_value.wait.return_value = None
        with self.assertRaisesRegex(serialhdl.error, "Timed out"):
            query.get_response_once(b"x", None, 12.)
        reactor.async_complete.assert_not_called()
        self.assertEqual(transport.connection_epoch, 1)

    @unittest.skipUnless(
        hasattr(serialhdl.SerialRetryCommand, "get_response_once")
        and "accept" in inspect.signature(serialhdl.SerialRetryCommand.get_response_once).parameters,
        "pre-stop-response pin",
    )
    def test_stop_query_ignores_unsolicited_inactive_state(self):
        transport = Mock(connection_epoch=0)
        reactor = transport.get_reactor.return_value
        reactor.monotonic.return_value = 10.
        query = serialhdl.SerialRetryCommand(transport, "trsync_state", 2)
        direct = {"#sent_time": 10.1, "#receive_time": 10.4,
                  "clock": 0, "can_trigger": False, "trigger_reason": 1}

        def reply(*args):
            receive = transport.register_response.call_args.args[0]
            receive(dict(direct, clock=1234))
            reactor.async_complete.assert_not_called()
            receive(direct)

        transport.raw_send_wait_ack.side_effect = reply
        completion = reactor.completion.return_value
        reactor.async_complete.side_effect = lambda target, response: setattr(
            target.wait, "return_value", response)
        self.assertEqual(query.get_response_once(
            b"x", None, 12., accept=lambda state: state["clock"] == 0), direct)
        reactor.async_complete.assert_called_once_with(completion, direct)

    def test_aggregate_deadline_is_shared_without_starving_later_stops(self):
        dispatch = mcu.TriggerDispatch.__new__(mcu.TriggerDispatch)
        reactor = Mock()
        reactor.monotonic.side_effect = [10., 12., 14.]
        dispatch._mcu = Mock()
        dispatch._mcu.get_printer().get_reactor.return_value = reactor
        dispatch._trdispatch = object()
        participants = [Mock() for _ in range(3)]
        dispatch._started = participants.copy()
        participants[0].stop.side_effect = TimeoutError("first expired")
        for participant in participants[1:]:
            participant.stop.return_value = mcu.MCU_trsync.REASON_HOST_REQUEST
        with (patch.object(mcu.chelper, "get_ffi", return_value=(Mock(), Mock())),
              self.assertLogs(level="ERROR"), self.assertRaisesRegex(TimeoutError, "first expired")):
            dispatch.stop(16.)
        for participant, deadline in zip(participants, (12., 14., 16.)):
            participant.stop.assert_called_once_with(deadline)
        self.assertEqual(len(dispatch.stop_results), 3)


if __name__ == "__main__":
    unittest.main()
