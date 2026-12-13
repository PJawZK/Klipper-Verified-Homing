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
        t.printer.lookup_object.return_value = None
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


if __name__ == "__main__":
    unittest.main()
