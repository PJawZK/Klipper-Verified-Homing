"""Host-side counter provenance checks; no physical feedback is implied."""
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, sys.argv.pop(1) + "/klippy")
import stepper


class CounterTests(unittest.TestCase):
    def setUp(self):
        self.motor = m = stepper.MCU_stepper.__new__(stepper.MCU_stepper)
        m._counter_epoch = 1
        m._step_dist = .025
        m._rotation_dist = 40.
        m._steps_per_rotation = 1600
        m._invert_dir = m._orig_invert_dir = False
        m._stepper_kinematics = object()
        m._mcu = Mock()
        m._trapq = object()
        m._stepqueue = Mock()
        m.get_mcu_position = Mock(return_value=100)
        m._set_mcu_position = Mock()
        m.set_trapq = Mock()
        m._query_mcu_position = Mock()
        self.original = m.get_counter_provenance()

    def test_rotation_distance_change(self):
        self.motor.set_rotation_distance(40.)
        self.assertEqual(self.motor.get_counter_provenance(), self.original)
        self.motor.set_rotation_distance(41.)
        self.assertNotEqual(self.motor.get_counter_provenance(), self.original)
        self.motor.set_rotation_distance(40.)
        self.assertNotEqual(self.motor.get_counter_provenance(), self.original)

    def test_direction_change_and_reversal(self):
        with patch.object(stepper.chelper, "get_ffi", return_value=(Mock(), Mock())):
            self.motor.set_dir_inverted(False)
            self.assertEqual(self.motor.get_counter_provenance(), self.original)
            self.motor.set_dir_inverted(True)
            self.motor.set_dir_inverted(False)
        self.assertNotEqual(self.motor.get_counter_provenance(), self.original)

    def test_reconnect_invalidates(self):
        self.motor._connect_counter_sync()
        self.motor._query_mcu_position.assert_called_once()
        self.assertNotEqual(self.motor.get_counter_provenance(), self.original)

    def test_coordinate_relabel_preserves_counter_provenance(self):
        with patch.object(stepper.chelper, "get_ffi", return_value=(Mock(), Mock())):
            self.motor.set_position([10., 20., 0.])
        self.motor._set_mcu_position.assert_called_once_with(100)
        self.assertEqual(self.motor.get_counter_provenance(), self.original)

    def test_kinematics_replacement_invalidates(self):
        self.motor._syncemitter = Mock()
        with patch.object(stepper.chelper, "get_ffi", return_value=(Mock(), Mock())):
            self.motor.set_stepper_kinematics(object())
        self.assertNotEqual(self.motor.get_counter_provenance(), self.original)


if __name__ == "__main__":
    unittest.main()
