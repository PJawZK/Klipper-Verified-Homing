"""Exercise the one-shot admission, UART restoration and supervisor receipts."""

import importlib.util
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from test_artsy_stationary_trial import trial

SOURCE = Path(__file__).resolve().parents[1] / "scripts/artsy_phase4a_observer.py"
SPEC = importlib.util.spec_from_file_location("artsy_phase4a_observer", SOURCE)
observer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(observer)


class Fields:
    all_fields = {"CHOPCONF": {"vsense": 1}}
    layout = {"vsense": ("CHOPCONF", 0), "irun": ("IHOLD_IRUN", 8),
              "ihold": ("IHOLD_IRUN", 0)}

    def __init__(self):
        self.registers = {"CHOPCONF": 0x40, "IHOLD_IRUN": 0x81717}

    def set_field(self, name, value, register_value):
        register, shift = self.layout[name]
        mask = (1 if name == "vsense" else 31) << shift
        self.registers[register] = (register_value & ~mask) | value << shift
        return self.registers[register]

    def get_field(self, name, value=None):
        register, shift = self.layout[name]
        if value is None:
            value = self.registers[register]
        return (value >> shift) & (1 if name == "vsense" else 31)


class Phase4ATest(unittest.TestCase):
    def driver_fixture(self):
        fields = Fields()
        helper = SimpleNamespace(name="stepper_y", req_hold_current=2.,
                                 _calc_current=Mock(return_value=(True, 21, 21)),
                                 get_current=Mock(return_value=(.7, .7, 2., 2.)))
        driver = SimpleNamespace(
            get_status=SimpleNamespace(__self__=SimpleNamespace(current_helper=helper)),
            mcu_tmc=Mock())
        driver.mcu_tmc.get_fields.return_value = fields
        driver.mcu_tmc.read_homing_register.return_value = 0x40
        move = Mock()
        move.preparation_deadline.return_value = 10
        move.cleanup_deadline.return_value = 20
        return driver, fields, move

    def test_enable_completion_timeout_stops_before_preparing_other_motor(self):
        printer = Mock(command_error=ValueError)
        printer.get_reactor.return_value.monotonic.return_value = 1.
        enables = printer.lookup_object.return_value
        line = enables.lookup_enable.return_value
        line.is_motor_enabled.return_value = False
        completion = Mock()
        completion.wait.side_effect = lambda deadline, pending: pending
        helper = SimpleNamespace(_artsy_enable_completion=completion, mcu_phase_offset=None)
        driver = SimpleNamespace(get_status=SimpleNamespace(__self__=helper))
        move = Mock()
        move.preparation_deadline.return_value = 5.
        with self.assertRaisesRegex(ValueError, "stepper_x enable did not complete"):
            observer.prepare_motor_enable(printer, {"stepper_x": driver, "stepper_y": driver}, move)
        enables.motor_debug_enable.assert_called_once_with("stepper_x", True)
        self.assertEqual(completion.wait.call_args.args[0], 5.)

    def test_exact_restore_uses_existing_transport_and_shared_deadlines(self):
        driver, fields, move = self.driver_fixture()
        uart = driver.mcu_tmc
        uart.write_homing_register.side_effect = [
            "readback_verified", "write_acknowledged", "write_acknowledged", "readback_verified"]
        report = []
        self.assertEqual(observer.prepare_current(driver, move, report), (.7, .7))
        move.add_cleanup.call_args.args[0]()
        self.assertEqual(uart.write_homing_register.call_args_list, [
            call("CHOPCONF", 0x41, 10, 1),
            call("IHOLD_IRUN", 0x81515, 10, 0),
            call("IHOLD_IRUN", 0x81717, 20, 0),
            call("CHOPCONF", 0x40, 20, 1),
        ])
        self.assertEqual(fields.registers, {"CHOPCONF": 0x40, "IHOLD_IRUN": 0x81717})

    def test_partial_uart_setup_attempts_both_restores_even_if_one_fails(self):
        driver, fields, move = self.driver_fixture()
        driver.mcu_tmc.write_homing_register.side_effect = [
            "readback_verified", ValueError("lost write acknowledgement"),
            ValueError("restore unconfirmed"), "readback_verified"]
        report = []
        with self.assertRaisesRegex(ValueError, "lost write"):
            observer.prepare_current(driver, move, report)
        with self.assertRaisesRegex(ValueError, "restore unconfirmed"):
            move.add_cleanup.call_args.args[0]()
        self.assertEqual([item[-1] for item in report],
                         ["readback_verified", "unconfirmed", "unconfirmed", "readback_verified"])
        self.assertEqual(fields.registers["CHOPCONF"], 0x40)

    def test_webhook_consumed_even_on_failed_first_request(self):
        printer = Mock(command_error=ValueError)
        printer.is_shutdown.return_value = False
        observer.install(printer)
        endpoint, handler = printer.lookup_object.return_value.register_endpoint.call_args.args
        self.assertEqual(endpoint, observer.ENDPOINT)
        first = Mock()
        with patch.object(observer, "observe", side_effect=ValueError("test failure")) as seek:
            with self.assertLogs(level="INFO"):
                handler(first)
            with self.assertRaisesRegex(ValueError, "already consumed"):
                handler(Mock())
        seek.assert_called_once()
        self.assertFalse(first.send.call_args.args[0]["pass"])
        printer.invoke_shutdown.assert_called_once()

    def test_development_rearms_only_after_valid_outcomes(self):
        printer = Mock(command_error=ValueError)
        printer.is_shutdown.return_value = False
        observer.install(printer, development=True)
        methods = dict(item.args for item in
                       printer.lookup_object.return_value.register_endpoint.call_args_list)
        handle = methods[observer.ENDPOINT]
        release = methods["kvh/release_artsy_xy"]
        with self.assertRaisesRegex(ValueError, "healthy completed"):
            release(Mock())

        def observe(printer, capability, report, budget):
            report.update(outcome="no_trigger", safe_to_rollback=True, y_untrusted=True)

        first, second = Mock(), Mock()
        first.get_float.return_value = 119.25
        second.get_float.return_value = 80.
        with (patch.object(observer, "observe", side_effect=observe) as seek,
              patch.object(observer, "release_xy") as native_release,
              self.assertLogs(level="INFO")):
            handle(first)
            released = Mock()
            release(released)
            native_release.assert_called_once_with(printer)
            released.send.assert_called_once_with({"released": True})
            handle(second)
        self.assertEqual([entry.args[-1] for entry in seek.call_args_list], [119.25, 80.])
        self.assertEqual(first.send.call_args.args[0]["outcome"], "no_trigger")

        with (patch.object(observer, "observe", side_effect=ValueError("uncertain stop")),
              self.assertLogs(level="INFO")):
            handle(first)
        with self.assertRaisesRegex(ValueError, "already consumed"):
            handle(second)
        printer.invoke_shutdown.assert_called_once()

    def test_pending_rpc_is_not_replayed_and_leaves_rollback_fenced(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            with patch.object(trial, "STATE", state), patch.object(
                    trial, "rpc_once", side_effect=[trial.RPCPending("lost reply"), {}]) as rpc:
                with self.assertRaisesRegex(trial.RPCPending, "lost reply"):
                    trial.endpoint_observation("candidate")
            self.assertTrue((state / "motion-pending").exists())
            self.assertFalse((state / "measurement-pass").exists())
        self.assertEqual([entry.args[1] for entry in rpc.call_args_list],
                         [observer.ENDPOINT, "emergency_stop"])

    def test_confirmed_no_trigger_clears_receipt_without_acceptance(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            with patch.object(trial, "STATE", state), patch.object(
                    trial, "rpc_once", return_value={"pass": False, "safe_to_rollback": True,
                                                     "reference_accepted": False, "trigger": None}):
                with self.assertRaisesRegex(trial.TrialError, "observation failed"):
                    trial.endpoint_observation("candidate")
            self.assertFalse((state / "motion-pending").exists())
            self.assertFalse((state / "measurement-pass").exists())
