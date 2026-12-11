import unittest

from extras.verified_homing import travel_comparison


class TravelComparisonTest(unittest.TestCase):
    def test_signed_differences_use_the_configured_working_span(self):
        cases = (
            # minimum, maximum, learned, measured, span, learned delta, measured delta
            (-34., 237., 273.425, 273.625, 271., 2.425, 2.625),
            (10., 110., 100., 100., 100., 0., 0.),
            (20., 120., 102., 98., 100., 2., -2.),
            (-10., 90., 95., 97., 100., -5., -3.),
        )
        for lo, hi, learned, measured, span, learned_delta, measured_delta in cases:
            with self.subTest(lo=lo, hi=hi, learned=learned, measured=measured):
                status = travel_comparison(lo, hi, learned, measured)
                self.assertEqual(status["minimum"], lo)
                self.assertEqual(status["maximum"], hi)
                self.assertEqual(status["working_span"], span)
                self.assertEqual(status["learned_reference_span"], learned)
                self.assertEqual(status["latest_measured_span"], measured)
                for source, delta in (("learned", learned_delta), ("measured", measured_delta)):
                    self.assertAlmostEqual(status[source + "_minus_configured"], delta)
                    self.assertAlmostEqual(status[source + "_minus_configured_percent"], delta / span * 100.)

    def test_missing_evidence_has_no_difference(self):
        status = travel_comparison(0., 100., None, None)
        self.assertIsNone(status["learned_minus_configured"])
        self.assertIsNone(status["measured_minus_configured_percent"])
