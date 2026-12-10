"""Hardware-free adaptive policy and supervisor regressions."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from offline import verified_homing as model
from test_artsy_phase4a import observer, trial


class AdaptivePolicyTest(unittest.TestCase):
    def test_nonzero_minimum_and_release_overrun(self):
        p = model.AdaptiveSpan(-10, 228.5, 5, 1)
        self.assertEqual(p.ceiling, 243.5)
        self.assertAlmostEqual(p.opposite_budget(4.9875), 238.5125)
        self.assertEqual(p.assess(240, complete=True, cleanup_confirmed=True), "review")

    def test_calibration_does_not_expand_envelope(self):
        p = model.AdaptiveSpan(0, 238.5, 5, 1)
        q = p.learn(240, complete=True, cleanup_confirmed=True, inspected=True)
        self.assertEqual(q.ceiling, p.ceiling)
        self.assertEqual(q.assess(241, complete=True, cleanup_confirmed=True), "consistent")
        self.assertEqual(q.assess(241.01, complete=True, cleanup_confirmed=True), "review")
        self.assertEqual(q.assess(244, complete=True, cleanup_confirmed=True), "fault")

    def test_no_learning_from_uncertain_or_unapproved_evidence(self):
        p = model.AdaptiveSpan(0, 238.5, 5, 1)
        for complete, cleanup, suspect, inspected in [
                (False, True, False, True), (True, False, False, True),
                (True, True, True, True), (True, True, False, False)]:
            with self.assertRaises(model.VerificationError):
                p.learn(240, complete=complete, cleanup_confirmed=cleanup,
                        limit_coincident=suspect, inspected=inspected)

    def test_limit_guard(self):
        p = model.AdaptiveSpan(0, 238.5, 5, 1)
        self.assertTrue(p.limit_coincident(119.25, 119.2, .25))
        self.assertFalse(p.limit_coincident(119.25, 105.9875, .25))
        self.assertTrue(p.limit_coincident(119.25, 119, .25))

    def test_invalid_configuration(self):
        for args in [(0, 0, 5, 1), (0, 1, -1, 0), (0, 1, 5, 1),
                     (0, 1, float("nan"), 0), (0, 1, 1, 0, 3)]:
            with self.assertRaises(model.VerificationError):
                model.AdaptiveSpan(*args)


class AdaptiveStoreTest(unittest.TestCase):
    def test_roundtrip_and_changed_profile(self):
        profile = dict(low=0, high=238.5, extension=5, tolerance=1, speed=75, ceiling=243.5)
        with tempfile.TemporaryDirectory() as d, patch.dict(sys.modules, {"verified_homing": model}):
            path = Path(d) / "reference.json"
            p = trial.load_adaptive_policy(profile, path)
            self.assertIsNone(p.learned)
            p = p.learn(240, complete=True, cleanup_confirmed=True, inspected=True)
            trial.save_adaptive_policy(profile, p, path)
            self.assertEqual(trial.load_adaptive_policy(profile, path), p)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(trial.TrialError):
                trial.load_adaptive_policy(dict(profile, speed=70), path)
            path.write_text("invalid")
            with self.assertRaises(ValueError):
                trial.load_adaptive_policy(profile, path)


if __name__ == "__main__":
    unittest.main()
