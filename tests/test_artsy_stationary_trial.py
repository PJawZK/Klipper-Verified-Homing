"""Simulate the Artsy switch and PID-1 rollback without SSH or systemd."""

import base64
from contextlib import ExitStack
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "scripts/artsy_stationary_trial.py"
SPEC = importlib.util.spec_from_file_location("artsy_stationary_trial", SOURCE)
trial = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(trial)


class StationaryTrialTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        state = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for key, path in {"STATE": state, "FENCE": state / "fence",
                          "ARMED": state / "armed", "DROPIN": state / "dropin/condition.conf"}.items():
            stack.enter_context(patch.object(trial, key, path))
        self.original = 1116
        self.candidate = 0
        self.candidate_loaded = False
        self.refuse_stop = False
        self.fail_start = False
        self.interrupt = False
        self.events = []
        self.props = stack.enter_context(patch.object(trial, "property_of", side_effect=self.property))
        stack.enter_context(patch.object(trial, "systemctl", side_effect=self.systemctl))
        stack.enter_context(patch.object(trial, "command", side_effect=self.run_command))
        stack.enter_context(patch.object(trial, "queued", return_value=False))
        stack.enter_context(patch.object(trial, "klippy_processes",
                                         side_effect=lambda: {self.original, self.candidate} - {0}))
        self.ready = stack.enter_context(patch.object(trial, "ready", side_effect=self.ready_pid))
        self.sample = stack.enter_context(patch.object(trial, "snapshot", side_effect=self.snapshot))
        stack.enter_context(patch.object(trial, "check_inputs"))
        self.moonraker = stack.enter_context(patch.object(trial, "check_moonraker"))
        stack.enter_context(patch.object(trial.time, "sleep"))

    def property(self, unit, field):
        if field == "MainPID":
            return str(self.original if unit == trial.ORIGINAL else self.candidate)
        if field == "ActiveState":
            return "active" if int(self.property(unit, "MainPID")) else "inactive"
        if field == "DropInPaths":
            return str(trial.DROPIN) if trial.DROPIN.exists() else ""
        if field == "LoadState":
            return "loaded" if self.candidate_loaded else "not-found"
        raise AssertionError(field)

    def systemctl(self, action, unit=None, **_):
        if action == "cat":
            return trial.DROPIN.read_text()
        if action == "daemon-reload":
            return ""
        self.events.append((action, unit))
        if (action, unit) == ("stop", trial.ORIGINAL):
            self.assertTrue(trial.FENCE.exists())
            self.original = 0
        elif (action, unit) == ("stop", trial.CANDIDATE):
            if self.refuse_stop:
                raise trial.TrialError("simulated stop failure")
            self.candidate = 0
        elif (action, unit) == ("start", trial.ORIGINAL):
            self.assertFalse(trial.FENCE.exists())
            self.assertEqual(self.candidate, 0)
            self.original = 2222
        else:
            raise AssertionError((action, unit))
        return ""

    def run_command(self, command, *args, **_):
        self.assertEqual(command, "/usr/bin/systemd-run")
        if f"--unit={trial.SUPERVISOR}" in args:
            self.submission = args
            return
        self.assertEqual(self.original, 0)
        self.assertTrue(trial.FENCE.exists())
        self.candidate_loaded = True
        self.candidate = 2323
        self.events.append(("launch", trial.CANDIDATE))
        if self.fail_start:
            raise trial.TrialError("simulated partial start")
        if self.interrupt:
            # PID 1 invokes rollback separately after an interrupted worker.
            raise SystemExit(143)

    def ready_pid(self, unit, *_):
        return self.original if unit == trial.ORIGINAL else self.candidate

    @staticmethod
    def snapshot(*_):
        return {"identity": {name: ["version"] for name in trial.MCUS},
                "comms": {name: {"bytes_retransmit": 0, "bytes_invalid": 0,
                                  "ready_bytes": 0, "upcoming_bytes": 0,
                                  "receive_seq": 10, "send_seq": 10} for name in trial.MCUS},
                "current": {name: [1.3054279037290106] * 2 for name in trial.DRIVERS}}

    def finish(self, expected, service_result="success"):
        with ExitStack() as context:
            context.enter_context(patch.object(trial.os, "geteuid", return_value=0))
            context.enter_context(patch.object(trial.sys, "argv", ["worker", "rollback"]))
            context.enter_context(patch.dict(trial.os.environ, {"SERVICE_RESULT": service_result}))
            context.enter_context(self.assertRaises(SystemExit))
            trial.main()
        self.assertEqual((trial.STATE / "result").read_text().strip(), expected)

    def test_pass_is_reported_only_after_original_is_ready(self):
        trial.switch()
        self.assertFalse((trial.STATE / "result").exists())
        self.finish("pass")
        self.assertEqual(self.events, [("stop", trial.ORIGINAL), ("launch", trial.CANDIDATE),
                                      ("stop", trial.CANDIDATE), ("start", trial.ORIGINAL)])
        self.moonraker.assert_called_with(2222, 20)

    def test_partial_candidate_start_is_rolled_back(self):
        self.fail_start = True
        with self.assertRaisesRegex(trial.TrialError, "partial start"):
            trial.switch()
        self.finish("trial-failed")
        self.assertEqual(self.original, 2222)

    def test_interrupted_worker_is_rolled_back_by_separate_stop_post(self):
        self.interrupt = True
        with self.assertRaises(SystemExit):
            trial.switch()
        self.finish("trial-failed", service_result="signal")
        self.assertFalse(trial.FENCE.exists())
        self.assertEqual(self.original, 2222)

    def test_supervisor_failure_after_measurement_still_rolls_back(self):
        trial.switch()
        self.finish("trial-failed", service_result="timeout")
        self.assertEqual(self.original, 2222)

    def test_failed_candidate_stop_leaves_original_fenced(self):
        trial.switch()
        self.refuse_stop = True
        self.finish("rollback-unconfirmed")
        self.assertEqual(self.original, 0)
        self.assertTrue(trial.FENCE.exists())
        self.assertTrue(trial.DROPIN.exists())

    def test_preflight_fault_has_no_service_side_effects(self):
        self.sample.side_effect = trial.TrialError("simulated active print")
        with self.assertRaises(trial.TrialError):
            trial.switch()
        self.finish("trial-failed")
        self.assertEqual(self.events, [])
        self.assertEqual(self.original, 1116)

    def test_unexpected_controller_counters_trigger_rollback(self):
        first = self.snapshot()
        second = json.loads(json.dumps(first))
        second["comms"]["mcu"]["bytes_retransmit"] = 1
        self.sample.side_effect = [first, first, first, second, first]
        with self.assertRaisesRegex(trial.TrialError, "counters changed"):
            trial.switch()
        self.finish("trial-failed")
        self.assertEqual(self.original, 2222)

    def test_fence_reload_failure_preserves_original(self):
        execute = self.systemctl
        with patch.object(trial, "systemctl", side_effect=[
                trial.TrialError("simulated reload failure")]):
            with self.assertRaises(trial.TrialError):
                trial.switch()
        self.assertTrue(trial.ARMED.exists())
        self.assertFalse(trial.FENCE.exists())
        with patch.object(trial, "systemctl", side_effect=execute):
            self.finish("trial-failed")
        self.assertEqual(self.original, 1116)
        self.assertEqual(self.events, [])

    def test_supervisor_submission_is_detached_with_stop_post(self):
        with ExitStack() as context:
            context.enter_context(patch.object(Path, "mkdir"))
            context.enter_context(patch.object(trial.os, "chown"))
            context.enter_context(patch.object(Path, "chmod"))
            account = context.enter_context(patch.object(trial.pwd, "getpwnam"))
            account.return_value.pw_gid = 1000
            trial.submit(base64.b64encode(b"example").decode())
        self.assertIn("--no-block", self.submission)
        self.assertTrue(any("ExecStopPost=" in arg and arg.endswith(" rollback")
                            for arg in self.submission))
        self.assertIn("--property=RuntimeMaxSec=110s", self.submission)
