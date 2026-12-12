import unittest

from offline.verified_homing import AdaptiveSpan, VerificationError, released_position


class NativeRange(unittest.TestCase):
    def release(self, direction, width, measured, tolerance=1., delta=5., reference=240.8125):
        anchor = 238.5 if direction == 1 else -34.
        policy = AdaptiveSpan(*sorted((anchor, anchor - direction * width)), 5., tolerance, reference)
        self.assertEqual(policy.assess(measured, complete=True, cleanup_confirmed=True), "consistent")
        return released_position(policy, anchor, direction, -direction, measured,
                                 direction * delta, require_working_fit=True, step_distance=.0125)

    def test_equal_or_rounded_endpoint_in_both_directions(self):
        for d in (-1, 1):
            for tolerance in (0., .01, 1., 300.):
                for width in (239.65, 240.8125, 240.813, 240.81874):
                    self.release(d, width, 240.8125, tolerance)
            for width in (240.81875, 240.819, 240.825):
                with self.assertRaisesRegex(VerificationError, "learned span"):
                    self.release(d, width, 240.825)
            self.release(d, 239.65, 240.8)
            with self.assertRaisesRegex(VerificationError, "measured span"):
                self.release(d, 240.8125, 240.8)
            with self.assertRaisesRegex(VerificationError, "Released position"):
                self.release(d, 239.65, 240.8, delta=.25)
