"""Hardware-free adaptive policy and supervisor regressions."""
import json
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

    def test_extension_and_tolerance_have_no_fixed_upper_bound(self):
        p = model.AdaptiveSpan(-10, 228.5, 50, 250)
        self.assertEqual(p.ceiling, 288.5)
        self.assertEqual(p.opposite_budget(4.5), 284.)

    def test_limit_guard(self):
        p = model.AdaptiveSpan(0, 238.5, 5, 1)
        self.assertTrue(p.limit_coincident(119.25, 119.2, .25))
        self.assertFalse(p.limit_coincident(119.25, 105.9875, .25))
        self.assertTrue(p.limit_coincident(119.25, 119, .25))

    def test_invalid_configuration(self):
        for args in [(0, 0, 5, 1), (0, 1, -1, 0), (0, 1, 5, -1),
                     (0, 1, float("nan"), 0), (0, 1, 1, 0, 3)]:
            with self.assertRaises(model.VerificationError):
                model.AdaptiveSpan(*args)


class AdaptiveStoreTest(unittest.TestCase):
    def test_absent_calibration_does_not_create_storage(self):
        profile = dict(low=0, high=238.5, extension=5, tolerance=1)
        with tempfile.TemporaryDirectory() as d, patch.dict(sys.modules, {"verified_homing": model}):
            root = Path(d) / "not-created"
            self.assertIsNone(trial.load_adaptive_policy(profile, root / "reference.json").learned)
            self.assertFalse(root.exists())

    def test_roundtrip_and_changed_profile(self):
        profile = dict(low=0, high=238.5, extension=5, tolerance=1, ceiling=243.5,
                       mechanical_profile={"speed": 75})
        with tempfile.TemporaryDirectory() as d, patch.dict(sys.modules, {"verified_homing": model}):
            path = Path(d) / "reference.json"
            p = trial.load_adaptive_policy(profile, path)
            self.assertIsNone(p.learned)
            p = p.learn(240, complete=True, cleanup_confirmed=True, inspected=True)
            trial.save_adaptive_policy(profile, p, path, samples=[239.9, 240.1])
            self.assertEqual(json.loads(path.read_text())["operator_observed_spans"],
                             [239.9, 240.1])
            self.assertEqual(trial.load_adaptive_policy(profile, path), p)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            relaxed = trial.load_adaptive_policy(dict(profile, tolerance=2), path)
            self.assertEqual(relaxed.learned, p.learned)
            with self.assertRaises(trial.TrialError):
                trial.load_adaptive_policy(dict(profile, mechanical_profile={"speed": 70}), path)
            path.write_text("invalid")
            with self.assertRaisesRegex(trial.TrialError, "Malformed"):
                trial.load_adaptive_policy(profile, path)
            path.unlink()
            path.symlink_to(Path(d) / "missing.json")
            with self.assertRaisesRegex(trial.TrialError, "opened safely"):
                trial.load_adaptive_policy(profile, path)


class AdaptiveSupervisorTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        state = patch.object(trial, "STATE", Path(directory.name))
        state.start()
        self.addCleanup(state.stop)
        self.policy = model.AdaptiveSpan(0, 238.5, 5, 1)
        self.profile = {"extension": 5., "tolerance": 1., "first_budget": 119.25}
        modules = patch.dict(sys.modules, {"observer": observer})
        modules.start()
        self.addCleanup(modules.stop)
        self.reply = {"kind": "adaptive", "profile": self.profile, "first_budget": 119.25,
                      "safe_to_rollback": True, "reference_accepted": False, "y_untrusted": True,
                      "outcome": "pair_observed", "commanded_span": 240.,
                      "commanded_halt_span": 240., "limit_coincident": False}

    def test_learning_requires_completed_inward_release_and_trust_remains_revoked(self):
        result = dict(self.reply, validation="review", final_release={"commanded_xy": [0., 5.]})
        self.assertEqual(trial.learning_sample(result, self.profile), 240.)
        for override in [
                {"final_release": None}, {"outcome": "no_trigger"}, {"limit_coincident": True},
                {"safe_to_rollback": False}, {"reference_accepted": True}, {"y_untrusted": False},
                {"profile": {}}, {"validation": "fault"}]:
            with self.subTest(override=override), self.assertRaises(trial.TrialError):
                trial.learning_sample(dict(result, **override), self.profile)

    def test_learned_median_requires_repeatability_and_only_changes_comparison(self):
        for samples in ([240.], [239., 241.], [240., float("nan")], [244., 244.]):
            with self.subTest(samples=samples), self.assertRaises(trial.TrialError):
                trial.propose_learned_policy(self.policy, samples)
        learned = trial.propose_learned_policy(self.policy, [240.825, 240.8, 240.81])
        self.assertEqual(learned.learned, 240.81)
        self.assertEqual(learned.ceiling, self.policy.ceiling)
        self.assertEqual(learned.assess(240.8, complete=True, cleanup_confirmed=True), "consistent")
        self.assertEqual(learned.assess(242., complete=True, cleanup_confirmed=True), "review")

    def test_menu_requires_two_fresh_pairs_and_separate_save_confirmation(self):
        profile = dict(self.profile, mechanical_profile={"speed": 75})
        first = dict(self.reply, profile=profile, validation="review", final_release={"ok": True})
        second = dict(first, commanded_span=240.025)
        choices = ["9", "5", "1", "10", "1", "11", "1", "11", "12",
                   "10", "1", "11", "1", "12", "0", "12", "1", "6"]
        with patch.object(trial, "read_session_input", side_effect=choices), \
                patch.object(trial, "check_session_candidate"), patch.object(trial, "settled_snapshot"), \
                patch.object(trial, "rpc", return_value=profile), \
                patch.object(trial, "load_adaptive_policy", return_value=self.policy), \
                patch.object(trial, "adaptive_observation", side_effect=[first, first, second, second]), \
                patch.object(trial, "save_adaptive_policy") as save:
            trial.development_session("candidate", 42, trial.time.monotonic() + 300)
        save.assert_called_once()
        self.assertAlmostEqual(save.call_args.args[1].learned, 240.0125)
        self.assertEqual(save.call_args.kwargs["samples"], (240., 240.025))

    def test_established_auto_uses_one_pair_and_double_check_uses_two(self):
        profile = dict(self.profile, mechanical_profile={"speed": 75})
        policy = self.policy.learn(240., complete=True, cleanup_confirmed=True, inspected=True)
        result = dict(self.reply, profile=profile, validation="consistent", final_release={"ok": True})
        choices = ["9", "5", "1", "10", "1", "13", "2", "10", "1", "6"]
        with patch.object(trial, "read_session_input", side_effect=choices), \
                patch.object(trial, "check_session_candidate"), patch.object(trial, "settled_snapshot") as idle, \
                patch.object(trial, "rpc", return_value=profile), \
                patch.object(trial, "load_adaptive_policy", return_value=policy), \
                patch.object(trial, "adaptive_observation", return_value=result) as observe:
            trial.development_session("candidate", 42, trial.time.monotonic() + 300)
        self.assertEqual(observe.call_count, 3)
        self.assertEqual(idle.call_count, 3)

    def test_first_failure_prevents_second_run_and_disagreement_rejects_batch(self):
        policy = self.policy.learn(240., complete=True, cleanup_confirmed=True, inspected=True)
        result = dict(self.reply, validation="consistent", final_release={"ok": True})
        deadline = trial.time.monotonic() + 300
        for verdict in ("no_trigger", "suspect_trigger", "review"):
            rejected = dict(result, validation=verdict)
            with patch.object(trial, "check_session_candidate"), patch.object(trial, "settled_snapshot"), \
                    patch.object(trial, "adaptive_observation", return_value=rejected) as observe:
                latest, reason = trial.adaptive_checks("candidate", 42, self.profile, policy, 2, 40, deadline)
            self.assertIsNone(latest)
            self.assertEqual(reason, "reference mismatch" if verdict == "review" else verdict)
            observe.assert_called_once()
        low, high = (dict(result, commanded_span=value) for value in (239.25, 240.75))
        with patch.object(trial, "check_session_candidate"), patch.object(trial, "settled_snapshot"), \
                patch.object(trial, "adaptive_observation", side_effect=[low, high]):
            self.assertEqual(trial.adaptive_checks("candidate", 42, self.profile, policy, 2, 40, deadline),
                             (None, "run-to-run mismatch"))

    def test_live_acceptance_receipt_requires_published_status_readback(self):
        accepted = {"reference_accepted": True, "safe_to_rollback": True,
                    "y_untrusted": False, "accepted_y": 3.5}
        result = dict(accepted, runs=[accepted])
        status = {"status": {"toolhead": {"position": [0., 3.5, 0., 0.], "homed_axes": ""}}}
        with patch.object(trial, "rpc_once", return_value=result), patch.object(trial, "rpc", return_value=status):
            with self.assertRaisesRegex(trial.TrialError, "does not confirm"):
                trial.live_y_acceptance("candidate", self.profile, self.policy, 1, "key", timeout=40)
            receipt = trial.STATE / "motion-pending"
            self.assertTrue(receipt.exists())
            receipt.unlink()
            status["status"]["toolhead"]["homed_axes"] = "y"
            self.assertEqual(trial.live_y_acceptance("candidate", self.profile, self.policy, 1,
                                                     "key", timeout=40), 3.5)
            self.assertFalse(receipt.exists())

    def test_traverse_requires_final_readback_not_just_successful_publication(self):
        accepted = {"reference_accepted": True, "safe_to_rollback": True,
                    "y_untrusted": False, "accepted_y": 3.5}
        result = dict(accepted, runs=[accepted], traverse={"start_y": 3.5, "target_y": 233.5})
        status = {"status": {"toolhead": {"position": [0., 3.5, 0., 0.], "homed_axes": "y"}}}
        with patch.object(trial, "rpc_once", return_value=result) as motion, \
                patch.object(trial, "rpc", return_value=status):
            with self.assertRaisesRegex(trial.TrialError, "does not confirm"):
                trial.live_y_acceptance("candidate", self.profile, self.policy, 1, "key",
                                        timeout=60, target=233.5)
            receipt = trial.STATE / "motion-pending"
            self.assertTrue(receipt.exists())
            receipt.unlink()
            status["status"]["toolhead"]["position"][1] = 233.5
            self.assertEqual(trial.live_y_acceptance("candidate", self.profile, self.policy, 1,
                                                     "key", timeout=60, target=233.5), 233.5)
            self.assertEqual(motion.call_args.args[2]["target_y"], 233.5)
            self.assertFalse(receipt.exists())

    def test_normal_trial_requires_attested_gcode_dispatch(self):
        accepted = {"reference_accepted": True, "safe_to_rollback": True,
                    "y_untrusted": False, "accepted_y": 3.5}
        result = dict(accepted, runs=[accepted], traverse={"start_y": 3.5, "target_y": 118.5})
        status = {"status": {"toolhead": {"position": [0., 118.5, 0., 0.], "homed_axes": "y"}}}
        with patch.object(trial, "rpc_once", return_value=result) as motion, \
                patch.object(trial, "rpc", return_value=status):
            with self.assertRaisesRegex(trial.TrialError, "Normal G-code execution unconfirmed"):
                trial.live_y_acceptance("candidate", self.profile, self.policy, 1, "key",
                                        timeout=60, target=118.5, normal_gcode=True)
            receipt = trial.STATE / "motion-pending"
            self.assertTrue(receipt.exists())
            receipt.unlink()
            result["normal_gcode"] = True
            self.assertEqual(trial.live_y_acceptance("candidate", self.profile, self.policy, 1, "key",
                                                     timeout=60, target=118.5, normal_gcode=True), 118.5)
            self.assertIs(motion.call_args.args[2]["normal_gcode"], True)
            self.assertFalse(receipt.exists())

    def test_x_observation_requires_retained_y_and_confirmed_cleanup(self):
        result = dict(axis="x", direction=-1, budget=120., leg_confirmed=True, x_untrusted=True,
                      y_retained=False, reference_accepted=False, safe_to_rollback=True,
                      outcome="no_trigger")
        with patch.object(trial, "rpc_once", return_value=result) as motion:
            with self.assertRaisesRegex(trial.TrialError, "restoration unconfirmed"):
                trial.live_first_x("candidate", 120., "key", timeout=60)
            receipt = trial.STATE / "motion-pending"
            self.assertTrue(receipt.exists())
            receipt.unlink()
            result["y_retained"] = True
            self.assertEqual(trial.live_first_x("candidate", 120., "key", timeout=60)["outcome"],
                             "no_trigger")
            self.assertEqual(motion.call_args.args[2]["budget"], 120.)
            self.assertFalse(receipt.exists())

    def test_paired_x_confirmation_checks_opposite_leg_ceiling(self):
        result = dict(axis="x", direction=-1, budget=150., x_untrusted=True, y_retained=True,
                      reference_accepted=False, safe_to_rollback=True, outcome="pair_observed",
                      opposite_ceiling=275., legs=[{"leg_confirmed": True},
                                                  {"leg_confirmed": True, "budget": 276.}])
        with patch.object(trial, "rpc_once", return_value=result) as motion:
            with self.assertRaisesRegex(trial.TrialError, "Paired X stop or ceiling unconfirmed"):
                trial.live_first_x("candidate", 150., "key", timeout=100, opposite=275.)
            receipt = trial.STATE / "motion-pending"
            self.assertTrue(receipt.exists())
            receipt.unlink()
            result["legs"][1]["budget"] = 275.
            self.assertEqual(trial.live_first_x("candidate", 150., "key", timeout=100,
                                                opposite=275.)["outcome"], "pair_observed")
            self.assertEqual(motion.call_args.args[2]["opposite_budget"], 275.)
            self.assertFalse(receipt.exists())

    def test_x_commissioning_saves_distinct_witnessed_pairs_then_compares(self):
        profile = dict(low=-34., high=249.5, extension=6.5, tolerance=1.,
                       mechanical_profile={"axis": "x", "speed": 75.})
        policy = model.AdaptiveSpan(-34., 249.5, 6.5, 1.)

        def pair(start, span):
            return dict(outcome="pair_observed", limit_coincident=False, final_release={"ok": True},
                        commanded_span=span, legs=[{"start": {"stepper_x": start}}])

        results = [pair(10, 273.4125), pair(10, 273.0), pair(20, 273.4375), pair(20, 273.425)]
        choices = ["1", "1", "1", "1", "1", "1", "1", "1", "2", "1", "1", "1"]
        with patch.object(trial, "read_session_input", side_effect=choices), \
                patch.object(trial, "check_session_candidate"), \
                patch.object(trial, "load_adaptive_policy", return_value=policy), \
                patch.object(trial, "save_adaptive_policy") as save, \
                patch.object(trial, "live_first_x", side_effect=results) as observe:
            trial.commission_x("candidate", 42, trial.time.monotonic() + 900, "key", profile)
        self.assertEqual(observe.call_count, 4)
        self.assertTrue(observe.call_args.kwargs["commissioning"])
        save.assert_called_once()
        self.assertAlmostEqual(save.call_args.args[1].learned, 273.425)
        self.assertEqual(save.call_args.args[2].name, "adaptive-x-reference.json")
        self.assertEqual(save.call_args.kwargs["samples"], (273.4125, 273.4375))

    def test_limit_coincident_result_is_reported_but_not_eligible_to_learn(self):
        self.reply["limit_coincident"] = True
        with patch.object(trial, "rpc_once", return_value=self.reply):
            result = trial.adaptive_observation("candidate", self.profile, self.policy)
        self.assertEqual(result["validation"], "suspect_trigger")
        self.assertFalse((trial.STATE / "motion-pending").exists())

    def test_excessive_halt_remains_fenced(self):
        self.reply["commanded_halt_span"] = 244.
        with patch.object(trial, "rpc_once", return_value=self.reply):
            with self.assertRaisesRegex(trial.TrialError, "halt outside envelope"):
                trial.adaptive_observation("candidate", self.profile, self.policy)
        self.assertTrue((trial.STATE / "motion-pending").exists())

    def test_lost_reply_is_never_replayed(self):
        with patch.object(trial, "rpc_once", side_effect=[trial.RPCPending("lost reply"), {}]) as rpc:
            with self.assertRaises(trial.RPCPending):
                trial.adaptive_observation("candidate", self.profile, self.policy)
        self.assertEqual([call.args[1] for call in rpc.call_args_list],
                         [observer.ENDPOINT_ADAPTIVE, "emergency_stop"])
        self.assertTrue((trial.STATE / "motion-pending").exists())


if __name__ == "__main__":
    unittest.main()
