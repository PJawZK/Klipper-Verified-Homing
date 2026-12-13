"""Admission-only private reference tests using the modern toolhead."""
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, sys.argv.pop(1) + "/klippy")
from toolhead import ToolHead
from kinematics.corexy import CoreXYKinematics


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.th = t = ToolHead.__new__(ToolHead)
        t.printer = Mock()
        t.printer.command_error = ValueError
        t.printer.get_start_args.return_value = {}
        t.printer.is_shutdown.return_value = False
        self.enable = Mock()
        self.enable.get_enable_provenance.return_value = (0, True)
        tracker = Mock()
        tracker.lookup_enable.return_value = self.enable
        t.printer.lookup_object.side_effect = lambda name, *args: (
            tracker if name == 'stepper_enable' else None)
        t.mcu = Mock()
        t.mcu.is_fileoutput.return_value = True
        t.kin = CoreXYKinematics.__new__(CoreXYKinematics)
        t.kin.limits = [(0., 200.)] * 3
        t.kin.rails = [Mock() for _ in range(3)]
        self.motor = Mock()
        self.motor.get_counter_provenance.return_value = (1, .025)
        self.motor.get_mcu_position.return_value = 100
        for rail in t.kin.rails:
            rail.get_range.return_value = (0., 200.)
            endstop = Mock()
            endstop.get_steppers.return_value = [self.motor]
            rail.get_endstops.return_value = [(endstop, "fixture")]
        t.commanded_pos = [100., 100., 10., 0.]
        t._homing_reference = None
        t._homing_reference_rejected = False
        t._rejected_reference_origin = None
        t.max_velocity = 100.
        t._move = Mock(side_effect=lambda pos, speed, private=False:
                       setattr(t, 'commanded_pos', list(pos)))
        for rail in t.kin.rails:
            info = rail.get_homing_info.return_value
            info.speed = 75.
            info.second_homing_speed = 30.
            info.retract_speed = 20.
        t.wait_moves = Mock()
        t.flush_step_generation = Mock()

    def begin(self):
        return self.th.begin_homing_reference(0, (0., 200.))

    def test_admission_invalidates_only_requested_axis(self):
        ref = self.begin()
        self.assertEqual(self.th.kin.limits, [(1., -1.), (0., 200.), (0., 200.)])
        self.assertEqual(ref.initial_counters, (100,))
        self.assertEqual(self.th.get_position(), [100., 100., 10., 0.])
        for operation in (self.begin,
                          lambda: self.th.move([110., 100., 10., 0.], 5.),
                          lambda: self.th.set_position([0., 0., 0., 0.]),
                          lambda: self.th.drip_move([110., 100., 10., 0.], 5., Mock())):
            with self.assertRaisesRegex(ValueError, "blocks motion"):
                operation()

    def test_live_and_api_admission_denied(self):
        self.th.mcu.is_fileoutput.return_value = False
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.begin()
        self.th.mcu.is_fileoutput.return_value = True
        self.th.printer.get_start_args.return_value = {"apiserver": "socket"}
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.begin()

    def test_pending_print_denied(self):
        sd = Mock()
        sd.current_file = object()
        self.th.printer.lookup_object.side_effect = None
        self.th.printer.lookup_object.return_value = sd
        with self.assertRaisesRegex(ValueError, "print pending"):
            self.begin()

    def test_provenance_and_rejection(self):
        ref = self.begin()
        self.th.check_reference_provenance(ref)
        self.motor.get_counter_provenance.return_value = (2, .025)
        with self.assertRaisesRegex(ValueError, "provenance changed"):
            self.th.check_reference_provenance(ref)
        self.th.reject_homing_reference(ref)
        with self.assertRaisesRegex(ValueError, "blocks motion"):
            self.th.check_homing_reference()


    def test_direct_motion_and_sd_resume_blocked(self):
        from extras.force_move import ForceMove
        from extras.virtual_sdcard import VirtualSD
        from extras.manual_stepper import ManualStepper
        self.begin()
        for cls, method, args in (
                (ForceMove, "manual_move", (self.motor, 1., 5.)),
                (VirtualSD, "do_resume", ()),
                (ManualStepper, "do_move", (1., 5., 0.)),
                (ManualStepper, "do_homing_move", (1., 5., 0., True, True, True))):
            obj = cls.__new__(cls)
            obj.printer = Mock()
            obj.printer.lookup_object.return_value = self.th
            with self.assertRaisesRegex(ValueError, "blocks motion"):
                getattr(obj, method)(*args)

    def test_motion_report_ignores_private_coordinates(self):
        from extras.motion_report import PrinterMotionReport
        self.begin()
        self.th.Coord = tuple
        self.th.commanded_pos[0] = 125.
        report = PrinterMotionReport.__new__(PrinterMotionReport)
        report.printer = Mock()
        report.printer.lookup_object.return_value = self.th
        report.last_status = {"live_position": (125., 100., 10., 0.)}
        status = report.get_status(0.)
        self.assertEqual(status["live_position"], (100., 100., 10., 0.))
        self.assertIsNone(status["live_velocity"])
        self.assertTrue(status["private_reference"])


    def test_disabled_motor_denies_admission(self):
        self.enable.get_enable_provenance.return_value = (0, False)
        with self.assertRaisesRegex(ValueError, "requires enabled motors"):
            self.begin()
        self.assertIsNone(self.th._homing_reference)

    def test_disable_and_reenable_invalidates_reference(self):
        ref = self.begin()
        self.enable.get_enable_provenance.return_value = (1, True)
        with self.assertRaisesRegex(ValueError, "enable continuity changed"):
            self.th.check_reference_provenance(ref)

    def test_native_disable_epoch_survives_reenable(self):
        from extras.stepper_enable import EnableTracking
        line = EnableTracking(self.motor, Mock())
        line.motor_enable(1.)
        initial = line.get_enable_provenance()
        line.motor_disable(2.)
        line.motor_enable(3.)
        self.assertEqual(line.get_enable_provenance(), (initial[0] + 1, True))

    def test_disable_callback_failure_invalidates_epoch(self):
        from extras.stepper_enable import EnableTracking
        line = EnableTracking(self.motor, Mock())
        line.motor_enable(1.)
        initial = line.get_enable_provenance()
        line.register_state_callback(Mock(side_effect=RuntimeError("callback")))
        with self.assertRaisesRegex(RuntimeError, "callback"):
            line.motor_disable(2.)
        self.assertNotEqual(line.get_enable_provenance(), initial)


    def test_private_move_and_rejection_hide_internal_position(self):
        ref = self.begin()
        target = [110., 100., 10., 0.]
        self.th.private_reference_move(ref, target, 10.)
        self.th._move.assert_called_once_with(target, 10., private=True)
        self.assertEqual(self.th.get_position(homing_ref=ref), target)
        self.assertEqual(self.th.get_position(), [100., 100., 10., 0.])
        self.assertEqual(self.th.kin.limits[0], (1., -1.))
        self.th.reject_homing_reference(ref)
        self.assertEqual(self.th.get_position(), [100., 100., 10., 0.])

    def test_private_move_admission_limits(self):
        ref = self.begin()
        for token, target, speed in (
                (object(), [110., 100., 10., 0.], 10.),
                (ref, [110., 101., 10., 0.], 10.),
                (ref, [110., 100., 11., 0.], 10.),
                (ref, [110., 100., 10., 1.], 10.),
                (ref, [201., 100., 10., 0.], 10.),
                (ref, [float("nan"), 100., 10., 0.], 10.),
                (ref, [110., 100., 10., 0.], 21.)):
            with self.assertRaises(ValueError):
                self.th.private_reference_move(token, target, speed)
        self.th._move.assert_not_called()

    def test_private_move_reentrancy_and_failure(self):
        ref = self.begin()
        target = [110., 100., 10., 0.]
        def interrupted(*args, **kwargs):
            with self.assertRaisesRegex(ValueError, "busy"):
                self.th.private_reference_move(ref, target, 10.)
            with self.assertRaisesRegex(ValueError, "busy"):
                self.th.reject_homing_reference(ref)
            raise RuntimeError("interrupted")
        self.th._move.side_effect = interrupted
        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.th.private_reference_move(ref, target, 10.)
        self.assertTrue(ref.failed)
        self.assertFalse(ref.busy)
        with self.assertRaisesRegex(ValueError, "unavailable"):
            self.th.private_reference_move(ref, target, 10.)

    def test_private_move_checks_continuity_after_motion(self):
        ref = self.begin()
        self.th._move.side_effect = lambda *a, **k: (
            setattr(self.enable.get_enable_provenance, "return_value", (1, True)))
        with self.assertRaisesRegex(ValueError, "enable continuity changed"):
            self.th.private_reference_move(ref, [110., 100., 10., 0.], 10.)
        self.assertTrue(ref.failed)


    def test_seek_release_sequence(self):
        from unittest.mock import patch
        ref = self.begin()
        self.motor.get_name.return_value = "stepper_x"
        rail = self.th.kin.rails[0]
        rail.get_homing_info.return_value.retract_dist = 5.
        def seek_move(*args, **kwargs):
            m = Mock()
            m.endstops = rail.get_endstops.return_value
            m.confirmed_triggers = frozenset(["fixture"])
            sp = Mock(stepper_name="stepper_x", start_pos=100,
                      trig_pos=200, halt_pos=200)
            m.stepper_positions = [sp]
            m.homing_move.side_effect = lambda pos, speed, **kw: (
                setattr(self.th, "commanded_pos", list(pos)))
            return m
        with patch("extras.homing.HomingMove", side_effect=seek_move):
            first = self.th.seek_homing_reference(ref, 200., 70.)
            self.assertEqual(first["stepper_x"], (100, 200, 200))
            with self.assertRaisesRegex(ValueError, "sequence"):
                self.th.seek_homing_reference(ref, 0., 20.)
            with self.assertRaisesRegex(ValueError, "release"):
                self.th.release_homing_reference(ref, 2.)
            self.th.release_homing_reference(ref, -3.)
            self.th.seek_homing_reference(ref, 0., 25.)
            self.assertEqual(ref.seek_count, 2)
            self.assertEqual(len(ref.captures), 2)
            self.assertEqual(self.th.get_position(), [100., 100., 10., 0.])

    def test_seek_requires_confirmed_trigger(self):
        from unittest.mock import patch
        ref = self.begin()
        with patch("extras.homing.HomingMove") as factory:
            move = factory.return_value
            move.endstops = [(Mock(), "fixture")]
            move.confirmed_triggers = frozenset()
            with self.assertRaisesRegex(ValueError, "trigger unconfirmed"):
                self.th.seek_homing_reference(ref, 200., 50.)
        self.assertTrue(ref.failed)
        self.assertFalse(ref.busy)
        self.assertEqual(ref.seek_count, 0)


if __name__ == "__main__":
    unittest.main()
