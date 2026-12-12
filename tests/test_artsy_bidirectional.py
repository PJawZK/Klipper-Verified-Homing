"""Hardware-free regression tests for the directional observation branch."""

from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch

from offline import verified_homing
from test_artsy_phase4a import observer, trial


def counters(a):
    return {"stepper_x": a, "stepper_y": -a}


class PairTest(unittest.TestCase):
    def setUp(self):
        self.printer = Mock(command_error=ValueError)
        self.printer.is_shutdown.return_value = False
        self.toolhead = Mock()
        self.toolhead.get_position.return_value = [0., 0., 0., 0.]
        self.toolhead.get_status.return_value = {"homed_axes": "x"}
        self.ref = self.toolhead.begin_homing_reference.return_value
        self.rail = Mock()
        self.rail.get_range.return_value = (0., 238.5)
        self.motors = {name: Mock(get_step_dist=Mock(return_value=.0125))
                       for name in observer.MOTORS}
        self.kin = SimpleNamespace(calc_position=lambda p: (
            (p["stepper_x"] + p["stepper_y"]) / 2,
            (p["stepper_x"] - p["stepper_y"]) / 2, 0.))
        self.epoch = {name: (0, 2) for name in observer.MOTORS}
        self.context = (self.toolhead, self.kin, self.rail, None, "y", self.motors, {})
        common = dict(leg_confirmed=True, outcome="trigger", mcu_stop=[("mcu", 1, None)],
                      counter_provenance_before=self.epoch,
                      counter_provenance_after=self.epoch)
        self.first = dict(common, direction=1, start=counters(0), trigger=counters(8000),
                          halt=counters(8001), commanded_overrun_xy=[0., .0125])
        self.release = dict(start=counters(8001), end=counters(7601), commanded_xy=[0., -5.])
        self.second = dict(common, direction=-1, start=counters(7601), trigger=counters(-11080),
                           halt=counters(-11080), commanded_overrun_xy=[0., 0.])
        self.final_release = dict(start=counters(-11080), end=counters(-10680),
                                  commanded_xy=[0., 5.])
        self.report = {}
        self.token = object()
        self.calls = []

    def fixture(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.dict(sys.modules, {
            "verified_homing": verified_homing,
            "mcu": SimpleNamespace(MCU_trsync=SimpleNamespace(REASON_ENDSTOP_HIT=1)),
        }))
        stack.enter_context(patch.object(observer, "observation_context", return_value=self.context))
        def seek(printer, capability, report, budget, *, ref, expected_start=None,
                 expected_provenance=None):
            self.assertIs(ref, self.ref)
            self.calls.append(report["direction"])
            if report["direction"] < 0:
                self.assertEqual(expected_start, self.release["end"])
                self.assertEqual(expected_provenance, self.first["counter_provenance_after"])
                report["pair_start_verified"] = True
            report.update(self.first if report["direction"] > 0 else self.second)
        self.seek = stack.enter_context(patch.object(observer, "observe", side_effect=seek))
        self.backoff = stack.enter_context(patch.object(observer, "_release_pair", side_effect=[self.release, self.final_release]))

    def run_pair(self):
        observer.observe_pair(self.printer, self.token, self.report, 119.25, 238.5)

    def test_failed_final_release_cannot_report_successful_pair_or_rollback(self):
        self.fixture()
        self.backoff.side_effect = [self.release, ValueError("final stop unconfirmed")]
        with self.assertRaisesRegex(ValueError, "final stop unconfirmed"):
            self.run_pair()
        self.assertEqual(self.report["stage"], "final_release")
        self.assertFalse(self.report["safe_to_rollback"])
        self.assertNotIn("outcome", self.report)
        self.toolhead.finish_homing_reference.assert_called_once_with(self.ref)

    def test_pair_retains_reference_and_measures_trigger_to_trigger_not_total_travel(self):
        self.fixture()
        self.run_pair()
        self.assertEqual(self.calls, [1, -1])
        self.assertEqual(self.backoff.call_count, 2)
        self.assertEqual([call.args[2]["direction"] for call in self.backoff.call_args_list], [1, -1])
        self.assertEqual(self.report["final_release"], self.final_release)
        self.toolhead.begin_homing_reference.assert_called_once_with(
            1, (-243.5, 119.25), observation=self.token,
            observation_direction=1, observation_pair=True)
        self.toolhead.finish_homing_reference.assert_called_once_with(self.ref)
        self.assertTrue(self.report["safe_to_rollback"])
        self.assertTrue(self.report["y_untrusted"])
        self.assertFalse(self.report["reference_accepted"])
        self.assertEqual(self.report["outcome"], "pair_observed")
        self.assertAlmostEqual(self.report["commanded_span"], 238.5)
        self.assertAlmostEqual(self.report["span_error"], 0.)

    def test_missing_first_trigger_never_releases_or_seeks_again(self):
        self.fixture()
        self.first.update(outcome="no_trigger", trigger=None)
        self.run_pair()
        self.assertEqual(self.calls, [1])
        self.backoff.assert_not_called()
        self.assertTrue(self.report["safe_to_rollback"])
        self.assertEqual(self.report["outcome"], "no_trigger")
        self.assertEqual(self.report["stage"], "first")
        self.toolhead.finish_homing_reference.assert_called_once_with(self.ref)

    def test_missing_second_trigger_retains_clean_stop_without_acceptance(self):
        self.fixture()
        self.second.update(outcome="no_trigger", trigger=None)
        self.run_pair()
        self.assertEqual(self.calls, [1, -1])
        self.assertTrue(self.report["safe_to_rollback"])
        self.assertEqual(self.report["outcome"], "no_trigger")
        self.assertNotIn("commanded_span", self.report)

    def test_failed_first_stop_cannot_authorize_release(self):
        self.fixture()
        self.first["leg_confirmed"] = False
        with self.assertRaisesRegex(ValueError, "First seek stop"):
            self.run_pair()
        self.backoff.assert_not_called()
        self.assertEqual(self.calls, [1])
        self.assertFalse(self.report["safe_to_rollback"])

    def test_release_failure_never_starts_second_seek(self):
        self.fixture()
        self.backoff.side_effect = ValueError("unconfirmed release")
        with self.assertRaisesRegex(ValueError, "unconfirmed release"):
            self.run_pair()
        self.assertEqual(self.calls, [1])
        self.assertFalse(self.report["safe_to_rollback"])

    def test_counter_jump_before_second_seek_fails_closed(self):
        self.fixture()
        self.second["start"] = counters(7602)
        with self.assertRaisesRegex(ValueError, "Counter continuity"):
            self.run_pair()
        self.assertFalse(self.report["safe_to_rollback"])
        self.assertNotIn("commanded_span", self.report)

    def test_provenance_change_fails_closed(self):
        self.fixture()
        self.second["counter_provenance_after"] = {"stepper_x": (0, 3), "stepper_y": (0, 2)}
        with self.assertRaisesRegex(ValueError, "Counter continuity"):
            self.run_pair()
        self.assertFalse(self.report["safe_to_rollback"])

    def test_actual_release_checks_counters_and_provenance(self):
        self.printer.lookup_object.side_effect = lambda name: self.toolhead if name == "toolhead" else enables
        enables = Mock()
        enables.lookup_enable.return_value.is_motor_enabled.return_value = True
        for name, motor in self.motors.items():
            motor.get_counter_provenance.return_value = self.epoch[name]
            motor.get_mcu_position.side_effect = [self.release["start"][name], self.release["end"][name]]
        with patch.dict(sys.modules, {"verified_homing": verified_homing}):
            result = observer._release_pair(self.printer, self.ref, self.first, self.motors,
                                             self.kin, {name: .0125 for name in self.motors})
        self.assertEqual(result["start"], self.release["start"])
        self.assertEqual(result["end"], self.release["end"])
        self.assertAlmostEqual(result["commanded_xy"][1], -5.)
        self.toolhead.release_homing_reference.assert_called_once_with(
            self.ref, -5., 5., speed=20.)
        self.toolhead.dwell.assert_called_once_with(1.)

    def test_prearm_counter_mismatch_and_disabled_motor_are_rejected(self):
        enables = self.printer.lookup_object.return_value
        enables.lookup_enable.return_value.is_motor_enabled.return_value = True
        for name, motor in self.motors.items():
            motor.get_counter_provenance.return_value = self.epoch[name]
            motor.get_mcu_position.return_value = self.release["end"][name]
        observer._assert_pair_start(self.printer, self.toolhead, self.ref, self.motors,
                                    self.release["end"], self.epoch)
        self.motors["stepper_x"].get_mcu_position.return_value += 1
        with self.assertRaisesRegex(ValueError, "Counter continuity lost before opposite seek"):
            observer._assert_pair_start(self.printer, self.toolhead, self.ref, self.motors,
                                        self.release["end"], self.epoch)
        enables.lookup_enable.return_value.is_motor_enabled.return_value = False
        with self.assertRaisesRegex(ValueError, "motor disabled before opposite seek"):
            observer._assert_pair_start(self.printer, self.toolhead, self.ref, self.motors,
                                        self.release["end"], self.epoch)
        self.toolhead.release_homing_reference.assert_not_called()

    def test_opposite_seek_never_reenables_a_disabled_motor(self):
        enables = self.printer.lookup_object.return_value
        enables.lookup_enable.return_value.is_motor_enabled.return_value = False
        move = Mock()
        move.preparation_deadline.return_value = 10.
        with self.assertRaisesRegex(ValueError, "disabled between combined seeks"):
            observer.prepare_motor_enable(self.printer, {"stepper_x": Mock()}, move,
                                          allow_enable=False)
        enables.motor_debug_enable.assert_not_called()

    def test_excessive_overrun_is_rejected_before_release_motion(self):
        self.printer.lookup_object.return_value = self.toolhead
        self.first["commanded_overrun_xy"] = [0., 5.]
        with patch.dict(sys.modules, {"verified_homing": verified_homing}):
            with self.assertRaisesRegex(ValueError, "overrun exceeds"):
                observer._release_pair(self.printer, self.ref, self.first, self.motors,
                                       self.kin, {name: .0125 for name in self.motors})
        self.toolhead.release_homing_reference.assert_not_called()


class DirectionAdmissionTest(unittest.TestCase):
    def test_reverse_and_pair_endpoints_absent_from_one_shot_mode(self):
        printer = Mock(command_error=ValueError)
        observer.install(printer)
        methods = [entry.args[0] for entry in printer.lookup_object.return_value.register_endpoint.call_args_list]
        self.assertEqual(methods, [observer.ENDPOINT])

    def test_pair_requires_independent_negative_trigger(self):
        printer = Mock(command_error=ValueError)
        printer.is_shutdown.return_value = False
        observer.install(printer, development=True)
        methods = dict(entry.args for entry in printer.lookup_object.return_value.register_endpoint.call_args_list)
        req = Mock()
        req.get_float.return_value = 80.
        def single(printer, capability, report, budget):
            report.update(outcome="trigger", safe_to_rollback=True, y_untrusted=True)
        def pair(printer, capability, report, first, second):
            report.update(outcome="pair_observed", safe_to_rollback=True, y_untrusted=True)
        with (patch.object(observer, "observe", side_effect=single),
              patch.object(observer, "observe_pair", side_effect=pair) as sequence,
              self.assertLogs(level="INFO")):
            methods[observer.ENDPOINT](req)
            with self.assertRaisesRegex(ValueError, "independent Y-"):
                methods[observer.ENDPOINT_PAIR](req)
            methods[observer.ENDPOINT_NEGATIVE](req)
            self.assertEqual(req.send.call_args.args[0]["direction"], -1)
            methods[observer.ENDPOINT_PAIR](req)
        sequence.assert_called_once()
        self.assertTrue(req.send.call_args.args[0]["pass"])


class SupervisorPairTest(unittest.TestCase):
    def test_negative_uses_separate_rpc_and_preserves_receipt_on_wrong_direction(self):
        clean = {"safe_to_rollback": True, "reference_accepted": False,
                 "y_untrusted": True, "budget": 80., "outcome": "trigger", "direction": 1}
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            with (patch.object(trial, "STATE", state),
                  patch.object(trial, "rpc_once", return_value=clean) as rpc):
                with self.assertRaisesRegex(trial.TrialError, "direction"):
                    trial.endpoint_observation("candidate", 80., direction=-1)
            rpc.assert_called_once_with("candidate", observer.ENDPOINT_NEGATIVE,
                                        {"budget": 80.}, timeout=18)
            self.assertTrue((state / "motion-pending").exists())

    def test_lost_pair_reply_is_not_replayed(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory)
            with (patch.object(trial, "STATE", state),
                  patch.object(trial, "rpc_once", side_effect=[trial.RPCPending("lost pair"), {}]) as rpc):
                with self.assertRaisesRegex(trial.RPCPending, "lost pair"):
                    trial.pair_observation("candidate", 119.25, 238.5)
            self.assertTrue((state / "motion-pending").exists())
            self.assertEqual(rpc.call_args_list, [
                call("candidate", observer.ENDPOINT_PAIR,
                     {"first_budget": 119.25, "second_budget": 238.5}, timeout=40),
                call("candidate", "emergency_stop", timeout=2)])

    def test_menu_blocks_pair_until_negative_then_dispatches_once(self):
        with (patch.dict(sys.modules, {"observer": observer}),
              patch.object(trial, "read_session_input", side_effect=["8", "7", "8", "233.5", "6"]),
              patch.object(trial, "check_session_candidate"),
              patch.object(trial, "settled_snapshot"),
              patch.object(trial, "endpoint_observation", return_value={"outcome": "trigger"}) as single,
              patch.object(trial, "pair_observation", return_value={"outcome": "pair_observed"}) as pair):
            trial.development_session("candidate", 42, trial.time.monotonic() + 100)
        single.assert_called_once_with("candidate", 119.25, direction=-1)
        pair.assert_called_once_with("candidate", 119.25, 233.5)
