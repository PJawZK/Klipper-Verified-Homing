from dataclasses import replace
import unittest

from offline.restricted_span import RestrictedObservation, RestrictedReference, propose_restricted


class RestrictedSpanTests(unittest.TestCase):
    def observation(self, axis="y", span=106., start_id="a", **kwargs):
        observation = RestrictedObservation(axis, span, "measurement-profile", start_id,
                                            True, True, False, True, True, True)
        return replace(observation, **kwargs)

    def reference(self, axis="y"):
        return RestrictedReference(axis, 240.8125, 1., 106., 2., "measurement-profile")

    def propose(self, samples, **kwargs):
        options = dict(axis="y", full_reference=240.8125, full_tolerance=1.,
                       restricted_tolerance=2., max_spread=4.)
        options.update(kwargs)
        return propose_restricted(samples, **options)

    def test_symmetric_classification(self):
        for axis in ("x", "y"):
            ref = self.reference(axis)
            for span, expected in ((240.8125, "full_span"), (104., "restricted_candidate"),
                                   (108., "restricted_candidate"), (108.01, "unknown_span"),
                                   (200., "unknown_span")):
                with self.subTest(axis=axis, span=span):
                    self.assertEqual(ref.classify(self.observation(axis, span)), expected)

    def test_invalid_evidence(self):
        ref = self.reference()
        for changes in (dict(complete=False), dict(cleanup_confirmed=False),
                        dict(limit_coincident=True), dict(counter_continuous=False),
                        dict(both_releases_confirmed=False), dict(conditions="different"),
                        dict(start_id=""), dict(span=float("nan")), dict(span=float("inf")),
                        dict(span=0.), dict(axis="x")):
            with self.subTest(changes=changes):
                self.assertEqual(ref.classify(replace(self.observation(), **changes)),
                                 "invalid_evidence")

    def test_distinct_reviewed_samples(self):
        samples = [self.observation(span=104.4125), self.observation(span=108.2125, start_id="b")]
        ref, evidence = self.propose(samples)
        self.assertAlmostEqual(ref.restricted_reference, 106.3125)
        self.assertAlmostEqual(evidence["variation"], 3.8)
        self.assertEqual(evidence["start_ids"], ("a", "b"))
        with self.assertRaises(ValueError):
            self.propose(samples, max_spread=1.)
        with self.assertRaises(ValueError):
            self.propose(samples, restricted_tolerance=1., max_spread=2.)

    def test_reject_incomplete_or_reused_calibration(self):
        first = self.observation()
        second = self.observation(start_id="b")
        for samples in ([first], [first, first], [first, replace(second, operator_confirmed=False)],
                        [first, replace(second, conditions="different")],
                        [first, replace(second, counter_continuous=False)]):
            with self.subTest(samples=samples), self.assertRaises(ValueError):
                self.propose(samples)

    def test_all_samples_must_fit_median(self):
        samples = [self.observation(span=104.), self.observation(span=104., start_id="b"),
                   self.observation(span=108., start_id="c")]
        with self.assertRaises(ValueError):
            self.propose(samples)

    def test_overlapping_or_invalid_ranges(self):
        for restricted, tolerance in ((239., 1.), (1., 1.), (106., float("inf")),
                                      (float("nan"), 2.), (250., 2.)):
            with self.subTest(restricted=restricted, tolerance=tolerance), self.assertRaises(ValueError):
                RestrictedReference("y", 240.8125, 1., restricted, tolerance, "profile")

    def test_candidate_does_not_require_new_owner_confirmation(self):
        # Runtime classification is not calibration approval or motion admission.
        self.assertEqual(self.reference().classify(self.observation(operator_confirmed=False)),
                         "restricted_candidate")
