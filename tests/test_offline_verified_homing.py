import ast
import os
from collections import namedtuple
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call

from offline.verified_homing import Capture, Release, VerificationError, verify_axis, xy_displacement


DISTANCES = {"stepper_x": 0.01, "stepper_y": 0.01}
HomingInfo = namedtuple("HomingInfo", "position_endstop speed positive_dir")


def samples(x, y):
    return {"stepper_x": round((x + y) * 100), "stepper_y": round((x - y) * 100)}


def rail(low, high, positive):
    return SimpleNamespace(
        get_range=lambda: (low, high),
        get_homing_info=lambda: HomingInfo(high if positive else low, 75.0, positive),
    )


class CoreXY:
    def calc_position(self, offsets):
        a, b = offsets["stepper_x"], offsets["stepper_y"]
        return [(a + b) / 2, (a - b) / 2, offsets["stepper_z"]]


def captures(axis, positive, measured):
    sign = 1 if positive else -1

    def position(distance):
        xy = [0, 0]
        xy[axis] = distance * sign
        return samples(*xy)

    return (
        Capture(position(-10), position(0), position(0.1), 1),
        Capture(position(-2), position(-measured), position(-measured), 1),
    )


class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.kinematics = CoreXY()
        self.sim = Mock(spec=["invalidate", "arm_endstop", "seek", "cancel_endstop",
                              "restore_driver", "release_and_settle", "accept",
                              "reject", "shutdown"])
        self.sim.invalidate.return_value = self.sim.reject.return_value = True
        self.sim.accept.return_value = True

    def run_axis(self, axis=0, positive=False, limits=(-34.0, 249.5), observed=None):
        low, high = limits
        if observed is None:
            observed = captures(axis, positive, high - low)
        self.sim.seek.side_effect = observed
        first, second = captures(axis, positive, high - low)
        self.sim.release_and_settle.return_value = Release(first.halt, second.start, 1)
        return verify_axis(self.sim, self.kinematics, rail(low, high, positive), axis,
                           DISTANCES, 0.25, (12, 290), release_range=(1, 4), max_overrun=0.25)

    def test_corexy_uses_individual_step_distances(self):
        distances = {"stepper_x": 0.02, "stepper_y": 0.01}
        self.assertEqual(xy_displacement(self.kinematics, distances, samples(0, 0),
                                         {"stepper_x": 50, "stepper_y": -100}), [0, 1])

    def test_both_configured_directions_and_axes(self):
        for axis, positive, limits in [(0, False, (-34.0, 249.5)), (1, True, (0.0, 238.5))]:
            with self.subTest(axis=axis):
                self.sim.reset_mock()
                self.assertAlmostEqual(self.run_axis(axis, positive, limits), limits[1] - limits[0])
                first = 1 if positive else -1
                self.assertEqual(self.sim.mock_calls, [
                    call.invalidate(axis), call.arm_endstop(axis), call.seek(axis, first, 75, 12),
                    call.cancel_endstop(), call.restore_driver(), call.release_and_settle(axis, -first, 4),
                    call.arm_endstop(axis), call.seek(axis, -first, 75, 290),
                    call.cancel_endstop(), call.restore_driver(), call.accept(axis, limits[0 if positive else 1]),
                ])

    def test_short_long_and_tolerance_boundary(self):
        for measured, accepted in [(283.25, True), (283.75, True),
                                   (283.24, False), (283.76, False)]:
            with self.subTest(measured=measured):
                self.sim.reset_mock()
                observed = captures(0, False, measured)
                if accepted:
                    self.assertAlmostEqual(self.run_axis(observed=observed), measured)
                else:
                    with self.assertRaisesRegex(VerificationError, "outside tolerance"):
                        self.run_axis(observed=observed)
                    self.sim.reject.assert_called_once_with(0)
                    self.sim.accept.assert_not_called()

    def test_rejects_provisional_state_on_invalid_capture(self):
        first, second = captures(0, False, 283.5)
        cases = [
            (replace(first, trigger=first.start), second),
            (first, replace(second, trigger=second.start)),
            (None, second),
            (first, None),
            (first, replace(second, counter_epoch=2)),
            (replace(first, counter_epoch=None), second),
            (replace(first, trigger={"stepper_x": 0}), second),
            (replace(first, trigger=samples(0, 1)), second),
            (first, replace(second, halt=samples(284, 0))),
            (first, TimeoutError("communication")),
        ]
        for observed in cases:
            with self.subTest(observed=observed):
                self.sim.reset_mock()
                with self.assertRaises((VerificationError, TimeoutError)):
                    self.run_axis(observed=observed)
                self.assertEqual(self.sim.mock_calls[0], call.invalidate(0))
                self.assertEqual(self.sim.mock_calls[-1], call.reject(0))
                self.assertEqual(self.sim.cancel_endstop.call_count, self.sim.seek.call_count)
                self.assertEqual(self.sim.restore_driver.call_count, self.sim.seek.call_count)
                self.sim.accept.assert_not_called()

    def test_partial_arm_failure_still_attempts_both_cleanup_operations(self):
        self.sim.arm_endstop.side_effect = TimeoutError("arming")
        with self.assertRaisesRegex(TimeoutError, "arming"):
            self.run_axis()
        self.assertEqual(self.sim.mock_calls, [
            call.invalidate(0), call.arm_endstop(0), call.cancel_endstop(),
            call.restore_driver(), call.reject(0),
        ])

    def test_cancel_failure_attempts_restore_and_prevents_second_search(self):
        self.sim.cancel_endstop.side_effect = RuntimeError("cancel")
        with self.assertRaisesRegex(VerificationError, "cancellation"):
            self.run_axis()
        self.sim.restore_driver.assert_called_once()
        self.sim.seek.assert_called_once()
        self.sim.shutdown.assert_called_once()
        self.sim.reject.assert_called_once_with(0)
        self.sim.accept.assert_not_called()

    def test_restore_failure_after_second_search_prevents_acceptance(self):
        self.sim.restore_driver.side_effect = [None, RuntimeError("restore")]
        with self.assertRaisesRegex(VerificationError, "restore"):
            self.run_axis()
        self.assertEqual(self.sim.cancel_endstop.call_count, 2)
        self.sim.reject.assert_called_once_with(0)
        self.sim.accept.assert_not_called()

    def test_normal_overrun_is_released_before_acceptance(self):
        first, second = captures(0, False, 283.5)
        second = replace(second, halt=samples(283.6, 0))
        self.sim.release_and_settle.side_effect = [
            Release(first.halt, second.start, 1),
            Release(second.halt, samples(281.6, 0), 1),
        ]
        self.assertAlmostEqual(self.run_axis(observed=(first, second)), 283.5)
        self.sim.accept.assert_called_once_with(0, 247.6)

    def test_excess_overrun_vetoes_release(self):
        first, second = captures(0, False, 283.5)
        with self.assertRaisesRegex(VerificationError, "overrun"):
            self.run_axis(observed=(first, replace(second, halt=samples(284, 0))))
        self.sim.release_and_settle.assert_called_once()
        self.sim.accept.assert_not_called()

    def test_release_checks_both_boundaries_and_motion(self):
        first, second = captures(0, False, 283.5)
        cases = [
            Release(samples(0, 0), second.start, 1),
            Release(first.halt, samples(0.1, 0), 1),
            Release(first.halt, samples(0.5, 0), 1),
            Release(first.halt, samples(5, 0), 1),
            Release(first.halt, samples(2, 1), 1),
            Release(first.halt, second.start, 2),
            Release(first.halt, samples(2.1, 0), 1),
        ]
        for release in cases:
            with self.subTest(release=release):
                self.sim.reset_mock()
                self.sim.release_and_settle.side_effect = [release]
                with self.assertRaises(VerificationError):
                    self.run_axis()
                self.sim.reject.assert_called_once_with(0)
                self.sim.accept.assert_not_called()

    def test_partial_invalidation_and_acceptance_route_to_rejection(self):
        for method in (self.sim.invalidate, self.sim.accept):
            with self.subTest(method=method):
                method.side_effect = RuntimeError("partial transition")
                with self.assertRaisesRegex(RuntimeError, "partial transition"):
                    self.run_axis()
                self.sim.reject.assert_called_once_with(0)
                method.side_effect = None
                self.sim.reset_mock()

    def test_unconfirmed_acceptance_invalidates_again(self):
        self.sim.accept.return_value = False
        with self.assertRaisesRegex(VerificationError, "Acceptance unconfirmed"):
            self.run_axis()
        self.sim.reject.assert_called_once_with(0)

    def test_unconfirmed_rejection_requests_shutdown(self):
        self.sim.invalidate.return_value = False
        self.sim.reject.return_value = False
        with self.assertRaisesRegex(VerificationError, "Rejection unconfirmed"):
            self.run_axis()
        self.sim.shutdown.assert_called_once_with()
        self.sim.seek.assert_not_called()


def source_members(filename, class_name, names=None):
    """Compile only reviewed classes or methods, without importing printer modules."""
    tree = ast.parse(filename.read_text(), filename=str(filename))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef)
               and node.name == class_name)
    if names is not None:
        cls.body = [node for node in cls.body if isinstance(node, ast.FunctionDef)
                    and node.name in names]
    namespace = {}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(filename), "exec"), namespace)
    return namespace[class_name]


@unittest.skipUnless(os.environ.get("KVH_SOURCE_ROOTS"), "pinned source fixtures not supplied")
class KlipperSourceTests(unittest.TestCase):
    def test_pinned_capture_and_corexy_methods_with_coordinate_relabeling(self):
        for directory in os.environ["KVH_SOURCE_ROOTS"].split(os.pathsep):
            with self.subTest(source=Path(directory).name):
                path = Path(directory)
                corexy = source_members(path / "kinematics/corexy.py", "CoreXYKinematics",
                                        {"calc_position"})
                stepper_position = source_members(path / "extras/homing.py", "StepperPosition")
                kin = corexy()
                kin.rails = [SimpleNamespace(get_name=lambda axis=axis: f"stepper_{axis}")
                             for axis in "xyz"]
                first, second = captures(0, False, 283.5)
                measured = []
                for ideal in (first, second):
                    samples_by_kind = [{}, {}, {}]
                    for name in DISTANCES:
                        stepper = SimpleNamespace(
                            get_name=lambda name=name: name,
                            get_mcu_position=Mock(side_effect=[ideal.start[name], ideal.halt[name]]),
                            get_past_mcu_position=Mock(return_value=ideal.trigger[name]),
                            # Simulated coordinate frame can change without altering counter history.
                            mcu_to_commanded_position=lambda count, offset=len(measured) * 1000:
                                count * 0.01 + offset,
                        )
                        sample = stepper_position(stepper, "xy")
                        sample.note_home_end(42)
                        for sample_map, position in zip(samples_by_kind,
                                                        (sample.start_pos, sample.trig_pos, sample.halt_pos)):
                            sample_map[name] = position
                    measured.append(Capture(*samples_by_kind, 1))
                sim = Mock()
                sim.invalidate.return_value = sim.reject.return_value = True
                sim.accept.return_value = True
                sim.release_and_settle.return_value = Release(first.halt, second.start, 1)
                sim.seek.side_effect = measured
                self.assertAlmostEqual(verify_axis(sim, kin, rail(-34, 249.5, False), 0,
                                                    DISTANCES, 0.25, (12, 290), release_range=(1, 4), max_overrun=0.25), 283.5)
                sim.accept.assert_called_once_with(0, 249.5)

    def test_invalidation_methods_clear_expected_axes_without_position_changes(self):
        for directory in os.environ["KVH_SOURCE_ROOTS"].split(os.pathsep):
            with self.subTest(source=Path(directory).name):
                path = Path(directory) / "kinematics/corexy.py"
                corexy = source_members(path, "CoreXYKinematics",
                                        {"clear_homing_state", "_motor_off"})
                kin = corexy()
                kin.limits = [(-34, 249.5), (0, 238.5), (-6, 235.1)]
                if hasattr(kin, "clear_homing_state"):
                    kin.clear_homing_state("x")
                    self.assertEqual(kin.limits, [(1.0, -1.0), (0, 238.5), (-6, 235.1)])
                else:
                    kin._motor_off(0)
                    self.assertEqual(kin.limits, [(1.0, -1.0)] * 3)
