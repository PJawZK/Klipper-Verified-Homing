"""Run Klippy transport methods against injected hardware-free boundaries."""

import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, sys.argv.pop(1) + "/klippy")
import mcu
import serialhdl
from extras import tmc_uart


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.dispatch = mcu.TriggerDispatch.__new__(mcu.TriggerDispatch)
        self.dispatch._mcu = Mock()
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
        transport.pending_notifications = {}
        transport.serialqueue = object()
        transport.ffi_lib = Mock()
        transport.reactor = Mock()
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
        transport.pending_notifications = {}
        transport.serialqueue = object()
        transport.ffi_lib = Mock()
        transport.reactor = Mock()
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


if __name__ == "__main__":
    unittest.main()
