import json
import unittest

from offline.verified_homing import VerificationError
from scripts import artsy_x_acceptance as acceptance


def pair(start, span, final):
    provenance = {"stepper_x": [0, 2], "stepper_y": [0, 2]}
    current = {"stepper_x": [1.3, 1.3], "stepper_y": [1.3, 1.3]}
    common = dict(outcome="trigger", leg_confirmed=True, limit_coincident=False, speed=75.,
                  counter_provenance_before=provenance, counter_provenance_after=provenance,
                  configured_sgthrs={"stepper_x": 130, "stepper_y": 130},
                  current_before=current, current_after=current, current_applied={"stepper_x": [.7, .7]},
                  commanded_overrun_xy=[0., 0.])
    first = dict(common, direction=-1, start=start, halt={"stepper_x": 10})
    second = dict(common, direction=1, start={"stepper_x": 20}, halt={"stepper_x": 30})
    return dict(axis="x", outcome="pair_observed", park_y=118.5, limit_coincident=False,
                reference_accepted=False, x_untrusted=True, y_retained=True,
                safe_to_rollback=True, legs=[first, second], commanded_span=span,
                trigger_to_trigger_xy=[span, 0.],
                release=dict(start=first["halt"], end=second["start"], commanded_xy=[5., 0.],
                             speed=20., settle_seconds=1.),
                final_release=dict(start=second["halt"], end=final, commanded_xy=[-5., 0.]))


class XAcceptancePreparationTest(unittest.TestCase):
    def setUp(self):
        self.samples = [pair({"stepper_x": 1}, 273.4125, {"stepper_x": 2}),
                        pair({"stepper_x": 2}, 273.4375, {"stepper_x": 3})]

    def test_import_only_explicitly_witnessed_pairs_with_rollback(self):
        lines = []
        for i, sample in enumerate(self.samples):
            lines.append(acceptance.OBSERVATION + json.dumps(sample))
            lines.append(acceptance.WITNESS + json.dumps(
                [item["commanded_span"] for item in self.samples[:i + 1]]))
        lines.append("FINAL: session-complete")
        with self.assertRaisesRegex(VerificationError, "rollback"):
            acceptance.witnessed_x_pairs("\n".join(lines))
        lines.append("PASS: original Klippy ready alone and Moonraker reconnected.")
        self.assertEqual(acceptance.witnessed_x_pairs("\n".join(lines)), self.samples)
        lines.pop(3)
        with self.assertRaisesRegex(VerificationError, "two operator-confirmed"):
            acceptance.witnessed_x_pairs("\n".join(lines))

    def test_prepared_limit_must_fit_contacts_and_both_released_positions(self):
        proposal = acceptance.reference_proposal(self.samples, anchor=-34., x_max=238., tolerance=1.)
        self.assertAlmostEqual(proposal["learned_span"], 273.425)
        self.assertTrue(proposal["requires_fresh_comparison"])
        for x_max in (234., 249.5):
            with self.subTest(x_max=x_max), self.assertRaises(VerificationError):
                acceptance.reference_proposal(self.samples, anchor=-34., x_max=x_max, tolerance=1.)
        self.samples[1]["legs"][0]["start"] = {"stepper_x": 9}
        with self.assertRaisesRegex(VerificationError, "counter continuity"):
            acceptance.reference_proposal(self.samples, anchor=-34., x_max=238., tolerance=1.)

    def test_overlay_contains_only_the_candidate_include_and_upper_limit(self):
        self.assertEqual(acceptance.candidate_overlay("/candidate/config/printer.cfg", 238.),
                         "[include /candidate/config/printer.cfg]\n\n[stepper_x]\nposition_max: 238\n")
        for path in ("relative.cfg", "/candidate/*.cfg", "/candidate/x.cfg\n[printer]"):
            with self.subTest(path=path), self.assertRaises(VerificationError):
                acceptance.candidate_overlay(path, 238.)
