import unittest
from unittest.mock import Mock, patch

from extras.verified_homing_reachability import VerifiedHomingReachability


class ReachabilityTest(unittest.TestCase):
    def setUp(self):
        self.policy = VerifiedHomingReachability.__new__(VerifiedHomingReachability)
        self.policy.axis_rules = {
            axis: {"clearance": (None, None), "corridor": (None, None)}
            for axis in "xy"}
        self.policy.order = ""
        self.policy.attended = False

    def test_optional_rules_and_native_order(self):
        self.assertTrue(self.policy._allows(0, "", [0, 0], False))
        self.assertTrue(self.policy._allows(1, "", [0, 0], False))
        self.assertEqual(self.policy.ordered_axes([0, 1, 2]), [0, 1, 2])
        self.policy.order = "yx"
        self.assertEqual(self.policy.ordered_axes([0, 1, 2]), [1, 0, 2])
        self.assertEqual(self.policy.ordered_axes([0, 2]), [0, 2])

    def test_mirrored_restrictions_for_either_axis(self):
        for index, axis in enumerate("xy"):
            for bounds, clear, restricted in (((-14, None), 10, -20), ((None, 14), -10, 20)):
                with self.subTest(axis=axis, bounds=bounds):
                    self.setUp()
                    self.policy.axis_rules[axis] = {"clearance": bounds, "corridor": (59, 176)}
                    pos = [0, 0]
                    pos[index], pos[1 - index] = 118, clear
                    self.assertTrue(self.policy._allows(index, "xy", pos, False))
                    self.assertFalse(self.policy._allows(index, "", pos, False))
                    self.assertTrue(self.policy._allows(index, "", pos, True))
                    pos[1 - index] = restricted
                    self.assertFalse(self.policy._allows(index, "xy", pos, True))
                    self.assertTrue(self.policy._allows(1 - index, "xy", pos, False))
                    pos[index] = 176
                    self.assertFalse(self.policy._allows(1 - index, "xy", pos, False))

    def test_both_rules_apply_in_intersection(self):
        self.policy.axis_rules["x"] = {"clearance": (10, 90), "corridor": (15, 85)}
        self.policy.axis_rules["y"] = {"clearance": (0, 100), "corridor": (20, 80)}
        self.assertTrue(all(self.policy._allows(i, "xy", [50, 50], False) for i in (0, 1)))
        self.assertFalse(self.policy._allows(0, "xy", [50, 15], True))
        self.assertFalse(self.policy._allows(1, "xy", [90, 50], True))

    def test_recovery_requires_trusted_corridor_and_rechecks_after_escape(self):
        self.policy.axis_rules["y"] = {"clearance": (-14, None), "corridor": (59, 176)}
        self.policy.parks = {"x": (100., 20.)}
        extra = self.policy.extra = Mock(g28_mode="policy")
        command = Mock(error=ValueError)
        command.get.return_value = "y"
        command.get_int.return_value = 1
        with patch.object(self.policy, "_pose", return_value=(Mock(), "x", [-20., 118.])):
            with self.assertRaisesRegex(ValueError, "trusted corridor"):
                self.policy.cmd_recover(command)
        extra._verify_axes.assert_not_called()
        pose = [Mock(), "xy", [-20., 118.]]
        with (patch.object(self.policy, "_pose", side_effect=lambda: tuple(pose)),
              patch.object(self.policy, "after_axis",
                           side_effect=lambda i, cmd: pose[2].__setitem__(0, 100.))):
            self.policy.cmd_recover(command)
        self.assertEqual([call.args[-1] for call in extra._verify_axes.call_args_list], ["x", "y"])
