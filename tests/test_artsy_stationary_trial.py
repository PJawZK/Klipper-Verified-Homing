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


class StagedSourceScanTest(unittest.TestCase):
    def test_timeout_identifies_git_tree_query_without_private_paths(self):
        expired = trial.subprocess.TimeoutExpired(["private-path"], 12)
        with (patch.object(trial.subprocess, "check_output", side_effect=expired) as invoke,
              self.assertRaisesRegex(trial.TrialError, "^git ls-tree as biqu timed out after 12s$")):
            trial.candidate_tracked_changes()
        args = invoke.call_args.args[0]
        self.assertIn("ls-tree", args)
        self.assertIn(trial.REVISION, args)

    def test_pinned_tree_detects_bytes_missing_files_and_mode_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            data = b"reviewed source\n"
            blob = trial.hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
            (root / "plain.py").write_bytes(data)
            (root / "run.sh").write_bytes(data)
            (root / "run.sh").chmod(0o755)
            tree = f"100644 blob {blob}\tplain.py\0" + f"100755 blob {blob}\trun.sh\0"
            with patch.object(trial, "NEW_SRC", root), patch.object(trial, "command", return_value=tree):
                self.assertEqual(trial.candidate_tracked_changes(), [])
                (root / "plain.py").write_bytes(data.replace(b"reviewed", b"modified"))
                self.assertEqual(trial.candidate_tracked_changes(), ["plain.py"])
                (root / "plain.py").unlink()
                (root / "run.sh").chmod(0o644)
                self.assertEqual(trial.candidate_tracked_changes(), ["plain.py", "run.sh"])
                (root / "run.sh").chmod(0o755)
                (root / "plain.py").symlink_to(root / "run.sh")
                self.assertEqual(trial.candidate_tracked_changes(), ["plain.py"])

    def test_reported_tracked_change_stops_preflight(self):
        with (patch.object(trial, "command", return_value=trial.REVISION),
              patch.object(trial, "candidate_tracked_changes", return_value=["klippy/toolhead.py"]),
              patch.object(trial, "check_manifest") as manifest,
              self.assertRaisesRegex(trial.TrialError, "Candidate tracked source changed")):
            trial.check_inputs()
        manifest.assert_not_called()


class StationaryTrialTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        state = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        for key, path in {"STATE": state, "FENCE": state / "fence",
                          "ARMED": state / "rollback-armed", "DROPIN": state / "dropin/condition.conf"}.items():
            stack.enter_context(patch.object(trial, key, path))
        self.original = 1116
        self.candidate = 0
        self.candidate_loaded = False
        self.refuse_stop = False
        self.fail_start = False
        self.interrupt = False
        self.sequence = 9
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
        self.evidence = stack.enter_context(patch.object(trial, "failure_evidence"))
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
        self.assertNotEqual(args[args.index("-I") + 1], str(trial.NEW_PTY))
        self.assertNotEqual(args[args.index("-a") + 1], str(trial.NEW_SOCK))
        self.candidate_loaded = True
        self.candidate = 2323
        self.events.append(("launch", trial.CANDIDATE))
        if self.fail_start:
            raise trial.TrialError("simulated partial start")
        if self.interrupt:
            # PID 1 invokes rollback separately after an interrupted worker.
            raise SystemExit(143)

    def ready_pid(self, unit, *_, **_options):
        return self.original if unit == trial.ORIGINAL else self.candidate

    def snapshot(self, *_, **_options):
        self.sequence += 1
        return {"identity": {name: ["version"] for name in trial.MCUS},
                "comms": {name: {"bytes_retransmit": 0, "bytes_invalid": 0,
                                  "ready_bytes": 0, "upcoming_bytes": 0,
                                  "receive_seq": self.sequence, "send_seq": self.sequence} for name in trial.MCUS},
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

    def test_phase4a_reuses_rollback_after_one_request(self):
        outcome = {"pass": True, "safe_to_rollback": True, "reference_accepted": False}
        with patch.object(trial, "phase4a_launcher", return_value=trial.STATE / "observer.py"), patch.object(
                trial, "rpc_once", return_value=outcome) as rpc:
            trial.switch(phase4a=True)
        self.assertEqual(self.sample.call_count, 2)
        rpc.assert_called_once()
        self.assertEqual(rpc.call_args.args[1], "kvh/observe_artsy_y")
        self.finish("pass")
        self.assertEqual(self.original, 2222)

    def test_phase4a_ambiguous_request_stops_candidate_and_keeps_fence(self):
        with patch.object(trial, "phase4a_launcher", return_value=trial.STATE / "observer.py"), patch.object(
                trial, "rpc_once", side_effect=[trial.RPCPending("lost reply"), {}]):
            with self.assertRaisesRegex(trial.RPCPending, "lost reply"):
                trial.switch(phase4a=True)
        self.finish("rollback-unconfirmed")
        self.assertEqual(self.candidate, 0)
        self.assertEqual(self.original, 0)
        self.assertTrue(trial.FENCE.exists())
        self.evidence.assert_called_once()

    def test_development_session_runs_two_observations_in_one_host_switch(self):
        from types import SimpleNamespace
        settings = SimpleNamespace(BUDGET=119.25, CURRENT=0.7, SPEED=75, THRESHOLD=130,
                                   PAIR_BUDGET=238.5, RELEASE_DISTANCE=5.,
                                   RELEASE_SPEED=20., RELEASE_SETTLE=1.)
        clean = {"safe_to_rollback": True, "reference_accepted": False, "y_untrusted": True}
        status = {"process_id": 2323, "state": "ready"}
        replies = [status, {**clean, "budget": 119.25, "outcome": "no_trigger"}, status,
                   {"released": True}, status, {**clean, "budget": 80., "outcome": "trigger"}]
        def historical_original(api, *args, **kwargs):
            result = self.snapshot(api, *args, **kwargs)
            if api == trial.ORIG_SOCK and self.original == 1116:
                result["comms"]["mcu"]["bytes_invalid"] = 25
            return result

        self.sample.side_effect = historical_original
        with (patch.dict(trial.sys.modules, {"observer": settings}),
              patch.object(trial, "phase4a_launcher", return_value=trial.STATE / "observer.py"),
              patch.object(trial, "read_session_input", side_effect=["1", "3", "2", "80", "1", "6"]),
              patch.object(trial, "rpc_once", side_effect=replies) as request):
            trial.switch(phase4a=True, development=True)
        self.assertEqual(self.events, [("stop", trial.ORIGINAL), ("launch", trial.CANDIDATE)])
        candidate_readiness = next(call for call in self.ready.call_args_list
                                   if call.args[0] == trial.CANDIDATE)
        self.assertEqual(candidate_readiness.args[5], 40)
        trial.check_inputs.assert_called_once()
        saved = json.loads((trial.STATE / "baseline").read_text())
        self.assertEqual(saved["comms"]["mcu"]["bytes_invalid"], 25)
        self.assertEqual([call.args[1] for call in request.call_args_list],
                         ["info", "kvh/observe_artsy_y", "info", "kvh/release_artsy_xy",
                          "info", "kvh/observe_artsy_y"])
        self.assertEqual([call.args[2] for call in request.call_args_list
                          if call.args[1] == "kvh/observe_artsy_y"],
                         [{"budget": 119.25}, {"budget": 80.}])
        self.finish("session-complete")
        self.assertEqual(self.original, 2222)

    def test_development_rejects_new_invalid_primary_bytes_before_switch(self):
        def growing_invalid(*args, **kwargs):
            result = self.snapshot(*args, **kwargs)
            result["comms"]["mcu"]["bytes_invalid"] = 25 if self.sequence == 10 else 26
            return result

        self.sample.side_effect = growing_invalid
        with (patch.object(trial, "phase4a_launcher", return_value=trial.STATE / "observer.py"),
              self.assertRaisesRegex(trial.TrialError, "invalid bytes changed from 25 to 26")):
            trial.switch(phase4a=True, development=True)
        self.assertEqual(self.events, [])
        self.assertFalse(trial.FENCE.exists())
        self.finish("trial-failed")

    def test_development_session_does_not_seek_on_start_or_attendance_eof(self):
        from types import SimpleNamespace
        settings = SimpleNamespace(BUDGET=119.25, CURRENT=0.7, SPEED=75, THRESHOLD=130,
                                   PAIR_BUDGET=238.5, RELEASE_DISTANCE=5.,
                                   RELEASE_SPEED=20., RELEASE_SETTLE=1.)
        with (patch.dict(trial.sys.modules, {"observer": settings}),
              patch.object(trial, "phase4a_launcher", return_value=trial.STATE / "observer.py"),
              patch.object(trial, "read_session_input", side_effect=EOFError),
              patch.object(trial, "rpc_once") as request):
            trial.switch(phase4a=True, development=True)
        request.assert_not_called()
        self.finish("session-complete")
        self.assertEqual(self.original, 2222)

    def test_development_disconnect_after_seek_submission_keeps_fence(self):
        from types import SimpleNamespace
        settings = SimpleNamespace(BUDGET=119.25, CURRENT=0.7, SPEED=75, THRESHOLD=130,
                                   PAIR_BUDGET=238.5, RELEASE_DISTANCE=5.,
                                   RELEASE_SPEED=20., RELEASE_SETTLE=1.)
        with (patch.dict(trial.sys.modules, {"observer": settings}),
              patch.object(trial, "phase4a_launcher", return_value=trial.STATE / "observer.py"),
              patch.object(trial, "read_session_input", return_value="1"),
              patch.object(trial, "rpc_once", side_effect=[
                  {"process_id": 2323, "state": "ready"}, trial.RPCPending("lost reply"), {}]) as request,
              self.assertRaisesRegex(trial.RPCPending, "lost reply")):
            trial.switch(phase4a=True, development=True)
        self.assertEqual([call.args[1] for call in request.call_args_list],
                         ["info", "kvh/observe_artsy_y", "emergency_stop"])
        self.finish("rollback-unconfirmed")
        self.assertEqual(self.candidate, 0)
        self.assertEqual(self.original, 0)
        self.assertTrue(trial.FENCE.exists())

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
        self.evidence.assert_called_once()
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
        samples = [self.snapshot() for _ in range(6)]
        samples[4]["comms"]["mcu"]["bytes_retransmit"] = 1
        self.sample.side_effect = samples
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
            context.enter_context(patch.object(trial, "STATE", trial.STATE / "new"))
            context.enter_context(patch.object(trial.os, "chown"))
            context.enter_context(patch.object(Path, "chmod"))
            account = context.enter_context(patch.object(trial.pwd, "getpwnam"))
            account.return_value.pw_gid = 1000
            trial.start_supervisor(base64.b64encode(b"example").decode(), "test")
        self.assertIn("--no-block", self.submission)
        self.assertTrue(any("ExecStopPost=" in arg and arg.endswith(" rollback")
                            for arg in self.submission))
        self.assertIn("--property=RuntimeMaxSec=110s", self.submission)

    def test_interactive_supervisor_uses_pty_and_retains_rollback(self):
        with (patch.object(trial, "STATE", trial.STATE / "interactive"),
              patch.object(trial.os, "chown"), patch.object(Path, "chmod"),
              patch.object(trial.pwd, "getpwnam") as account,
              patch.object(trial.subprocess, "Popen") as invoke):
            account.return_value.pw_gid = 1000
            relay = invoke.return_value.__enter__.return_value
            relay.poll.return_value = None
            relay.returncode = 0

            def finish_rollback(_delay):
                relay.terminate.assert_not_called()
                (trial.STATE / "result").write_text("session-complete\n")

            relay.wait.side_effect = [trial.subprocess.TimeoutExpired("relay", 2), 0]
            with patch.object(trial.time, "sleep", side_effect=finish_rollback):
                trial.start_supervisor(base64.b64encode(b"example").decode(), "test",
                                       phase4a=True, development=True)
            relay.terminate.assert_called_once()
        args = invoke.call_args.args[0]
        self.assertIn("--pty", args)
        self.assertNotIn("--pipe", args)
        self.assertIn("--wait", args)
        self.assertIn("--property=RuntimeMaxSec=20min", args)
        self.assertTrue(any("ExecStopPost=" in arg and "rollback-session </dev/null >/dev/null" in arg
                            for arg in args))

    def prior_abort(self):
        for name, data in {
            "worker.py": "# old worker\n",
            "report": "Rollback: preflight ended before service changes.\n",
            "result": "trial-failed\n",
        }.items():
            (trial.STATE / name).write_text(data)

    def test_preflight_only_abort_allows_new_supervisor_and_preserves_old_report(self):
        with tempfile.TemporaryDirectory() as parent:
            state = Path(parent) / "trial"
            state.mkdir()
            with ExitStack() as context:
                context.enter_context(patch.object(trial, "STATE", state))
                context.enter_context(patch.object(trial.os, "chown"))
                context.enter_context(patch.object(trial.pwd, "getpwnam")).return_value.pw_gid = 1000
                self.prior_abort()
                trial.start_supervisor(base64.b64encode(b"new").decode(), "newattempt")
            saved, = Path(parent).glob("trial.archived-*")
            self.assertIn("before service changes", (saved / "report").read_text())
            self.assertEqual((state / "worker.py").read_bytes(), b"new")

    def test_failed_transient_supervisor_is_reset_before_archiving(self):
        loaded = True

        def properties(unit, field):
            if unit == trial.SUPERVISOR:
                return {"LoadState": "loaded" if loaded else "not-found",
                        "ActiveState": "failed" if loaded else "inactive",
                        "MainPID": "0", "ControlPID": "0"}[field]
            return self.property(unit, field)

        def reset(*args):
            nonlocal loaded
            self.assertEqual(args, ("reset-failed", trial.SUPERVISOR))
            loaded = False

        with tempfile.TemporaryDirectory() as parent:
            state = Path(parent) / "trial"
            state.mkdir()
            with (patch.object(trial, "STATE", state),
                  patch.object(trial, "property_of", side_effect=properties),
                  patch.object(trial, "systemctl", side_effect=reset)):
                self.prior_abort()
                trial.archive_prior_attempt()
            self.assertFalse(state.exists())
        self.assertFalse(loaded)

    def test_armed_attempt_cannot_be_archived_for_retry(self):
        self.prior_abort()
        trial.ARMED.touch()
        with self.assertRaisesRegex(trial.TrialError, "outcome is not eligible"):
            trial.archive_prior_attempt()
        self.assertTrue(trial.ARMED.exists())
        self.assertEqual(self.events, [])

    def previous_candidate_timeout(self, state):
        for name, value in {
            "worker.py": "# previous worker",
            "report": "Original fenced and stopped. Starting one bounded stationary candidate.\n"
                      "STOP: timeout\nROLLBACK UNCONFIRMED: timeout\n",
            "result": "rollback-unconfirmed\n",
            "attempt": "previous",
            "baseline": "{}",
            "rollback-armed": "",
        }.items():
            (state / name).write_text(value)

    def test_interrupted_rollback_report_requires_live_readiness_before_archival(self):
        with tempfile.TemporaryDirectory() as parent:
            state = Path(parent) / "trial"
            state.mkdir()
            self.previous_candidate_timeout(state)
            (state / "result").unlink()
            for name in ("development-session", "session-complete", "candidate-start"):
                (state / name).touch()
            with (state / "report").open("a") as report:
                report.write("Rollback: candidate unit stopped. Checking Klippy process exclusivity.\n"
                             "Rollback: original unit start completed; checking readiness and measurements.\n")
            with (patch.object(trial, "STATE", state),
                  patch.object(trial, "check_moonraker") as moonraker):
                moonraker.side_effect = trial.TrialError("Moonraker unavailable")
                with self.assertRaisesRegex(trial.TrialError, "Moonraker unavailable"):
                    trial.archive_prior_attempt()
                self.assertTrue(state.exists())
                moonraker.side_effect = None
                trial.archive_prior_attempt()
            saved, = Path(parent).glob("trial.archived-*")
            self.assertFalse((saved / "result").exists())
            self.assertFalse(state.exists())

    def test_candidate_timeout_can_be_archived_after_verified_recovery(self):
        with tempfile.TemporaryDirectory() as parent:
            state = Path(parent) / "trial"
            state.mkdir()
            self.previous_candidate_timeout(state)
            with patch.object(trial, "STATE", state):
                trial.archive_prior_attempt()
            saved, = Path(parent).glob("trial.archived-*")
            self.assertIn("ROLLBACK UNCONFIRMED", (saved / "report").read_text())
            self.assertFalse(state.exists())
        self.moonraker.assert_called_once_with(1116, 8)
        self.assertEqual(self.events, [])

    def test_prior_candidate_timeout_keeps_state_if_moonraker_is_unconfirmed(self):
        self.previous_candidate_timeout(trial.STATE)
        self.moonraker.side_effect = trial.TrialError("Moonraker unavailable")
        with self.assertRaisesRegex(trial.TrialError, "Moonraker unavailable"):
            trial.archive_prior_attempt()
        self.assertTrue(trial.ARMED.exists())
        self.assertEqual(self.events, [])

    def test_prior_candidate_timeout_keeps_state_if_fenced(self):
        self.previous_candidate_timeout(trial.STATE)
        trial.FENCE.touch()
        with self.assertRaisesRegex(trial.TrialError, "service fence or job"):
            trial.archive_prior_attempt()
        self.moonraker.assert_not_called()
        self.assertTrue(trial.FENCE.exists())
        self.assertEqual(self.events, [])


class NativeZHandoffReceiptTest(unittest.TestCase):
    def test_receipt_requires_matching_xyz_readback(self):
        from scripts import artsy_phase4a_observer as observer

        result = {"safe_to_rollback": True, "homed_axes": "xyz", "position": [91.24, 118.5, 0.7]}
        for axes in ("xy", "xyz"):
            with (self.subTest(axes=axes), tempfile.TemporaryDirectory() as directory,
                  patch.dict(trial.sys.modules, {"observer": observer}),
                  patch.object(trial, "STATE", Path(directory)),
                  patch.object(trial, "rpc_once", return_value=result) as dispatch,
                  patch.object(trial, "rpc", return_value={"status": {"toolhead": {
                      "homed_axes": axes, "position": [*result["position"], 0.]}}})):
                deadline = trial.time.monotonic() + 200
                if axes == "xy":
                    with self.assertRaisesRegex(trial.TrialError, "XYZ readback differs"):
                        trial.live_z_handoff("socket", "key", deadline=deadline)
                else:
                    self.assertEqual(trial.live_z_handoff("socket", "key", deadline=deadline),
                                     result["position"])
                dispatch.assert_called_once_with("socket", observer.ENDPOINT_Z_HANDOFF,
                                                 {"key": "key"}, timeout=135)
                self.assertEqual((trial.STATE / "motion-pending").exists(), axes == "xy")


class ManifestTest(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.source = self.root / "klipper"
        self.cfg = self.root / "config/printer.cfg"
        expected = {}
        for name, content in {
            "config/printer.cfg": "[include Macros/live/*.cfg] # effective wildcard\n",
            "config/Macros/live/main.cfg": "[include ../macro.inc]\n",
            "config/Macros/macro.inc": "[gcode_macro LIVE]\ngcode: G90\n",
            "addons/shaketune/__init__.py": "# exact package\n",
            "klipper/klippy/extras/BDsensor.py": "# exact sensor\n",
        }.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = content.encode()
            path.write_bytes(data)
            expected[name] = trial.hashlib.sha256(data).hexdigest()
        (self.source / "klippy/extras/shaketune").symlink_to(self.root / "addons/shaketune")
        stack.enter_context(patch.multiple(trial, STAGED=self.root, NEW_SRC=self.source,
                                           NEW_CFG=self.cfg, INPUTS=expected))
        self.expected = expected

    def test_inactive_historical_cfg_backups_do_not_change_manifest(self):
        (self.root / "config/printer-20251201.cfg").write_text("[include /gone.cfg]\n")
        (self.root / "config/Macros/old.cfg").write_text("[include nowhere.cfg]\n")
        trial.check_manifest()

    def test_wildcard_matching_backup_is_an_unexpected_active_file(self):
        name = "config/Macros/live/backup.cfg"
        data = b"[gcode_macro BACKUP]\ngcode: G91\n"
        (self.root / name).write_bytes(data)
        with patch("builtins.print") as report, self.assertRaises(trial.TrialError):
            trial.check_manifest()
        report.assert_called_with(
            "Manifest:", f"Unexpected: {name!r} expected=<absent> "
            f"actual={trial.hashlib.sha256(data).hexdigest()}", flush=True)

    def test_modified_and_missing_include_reports_hashes(self):
        modified = "config/Macros/live/main.cfg"
        missing = "config/Macros/macro.inc"
        data = (self.root / modified).read_bytes() + b"# changed\n"
        (self.root / modified).write_bytes(data)
        (self.root / missing).unlink()
        with patch("builtins.print") as report, self.assertRaises(trial.TrialError):
            trial.check_manifest()
        report.assert_any_call(
            "Manifest:", f"Modified: {modified!r} expected={self.expected[modified]} "
            f"actual={trial.hashlib.sha256(data).hexdigest()}", flush=True)
        report.assert_any_call(
            "Manifest:", f"Missing: {missing!r} expected={self.expected[missing]} actual=<absent>",
            flush=True)


class HbbProfileTest(unittest.TestCase):
    def test_native_gate_only_ignores_audited_led_colors(self):
        # Reviewed Artsy button profile with the user's updated HBB colors.
        profile = {'gcode_button key1': {'pin': 'HBB: gpio25',
                               'press_gcode': '\nSET_LED LED=HBB_LED RED=0 GREEN=1 BLUE=0 INDEX=1 TRANSMIT=1',
                               'release_gcode': '\n'
                                                'M112\n'
                                                'SET_LED LED=HBB_LED RED=1 GREEN=0 BLUE=0 INDEX=1 TRANSMIT=1'},
         'gcode_button key2': {'pin': 'HBB: gpio26',
                               'press_gcode': '\nSET_LED LED=HBB_LED RED=0 GREEN=0.5 BLUE=0.5 INDEX=2',
                               'release_gcode': '\n'
                                                'RECOVER_FIRMWARE_RESTART\n'
                                                'SET_LED LED=HBB_LED RED=0.5 GREEN=0 BLUE=0.5 INDEX=2\n'
                                                'debounce: 50'},
         'gcode_button key3': {'pin': 'HBB: gpio27',
                               'press_gcode': '\nSET_LED LED=HBB_LED RED=0.5 GREEN=0.5 BLUE=0.5 INDEX=3',
                               'release_gcode': '\nG28 Z\nSET_LED LED=HBB_LED RED=0 GREEN=0 BLUE=0.5 INDEX=3'},
         'gcode_button key4': {'pin': 'HBB: gpio19',
                               'press_gcode': '\nSET_LED LED=HBB_LED RED=0.5 GREEN=0 BLUE=0.5 INDEX=4',
                               'release_gcode': '\nG28\nSET_LED LED=HBB_LED RED=0 GREEN=1 BLUE=0.5 INDEX=4'},
         'gcode_button key5': {'pin': 'HBB: gpio18',
                               'press_gcode': '\nSET_LED LED=HBB_LED RED=0.5 GREEN=1 BLUE=0.5 INDEX=5',
                               'release_gcode': '\nM84\nSET_LED LED=HBB_LED RED=1 GREEN=0.5 BLUE=0.5 INDEX=5'},
         'gcode_button key6': {'pin': 'HBB: gpio13',
                               'press_gcode': '',
                               'release_gcode': '\nM104 S220\nSET_LED LED=HBB_LED RED=0 GREEN=1 BLUE=0 INDEX=6'},
         'gcode_button key7': {'pin': 'HBB: gpio12',
                               'press_gcode': '',
                               'release_gcode': '\nM140 S40\nSET_LED LED=HBB_LED RED=0 GREEN=1 BLUE=0 INDEX=7'}}
        self.assertFalse(trial.audited_hbb(profile))
        self.assertTrue(trial.audited_hbb(profile, allow_led_colors=True))
        for button, option, old, new in (
                ("key1", "release_gcode", "M112", "M84"),
                ("key2", "release_gcode", "RECOVER_FIRMWARE_RESTART", "G28"),
                ("key2", "release_gcode", "debounce: 50", "debounce: 10"),
                ("key3", "pin", "gpio27", "gpio28"),
                ("key4", "release_gcode", "INDEX=4", "INDEX=7"),
                ("key5", "press_gcode", "LED=HBB_LED", "LED=other"),
                ("key5", "press_gcode", "BLUE=0.5", "BLUE=0.5 TRANSMIT=1"),
                ("key7", "release_gcode", "M140 S40", "M140 S90")):
            with self.subTest(button=button, option=option, new=new):
                changed = json.loads(json.dumps(profile))
                key = "gcode_button " + button
                changed[key][option] = changed[key][option].replace(old, new)
                self.assertFalse(trial.audited_hbb(changed, allow_led_colors=True))


class StatusGatesTest(unittest.TestCase):
    def setUp(self):
        mock_profile = patch.object(trial, "audited_hbb", return_value=True)
        self.profile = mock_profile.start()
        self.addCleanup(mock_profile.stop)
        stats = {key: 0 for key in trial.COUNTERS}
        self.status = {name: {"state": "PRESSED"} for name in trial.BUTTONS}
        self.status.update({name: {"target": 0} for name in trial.HEATERS})
        self.status.update({name: {"mcu_version": "v", "mcu_build_versions": "b",
                                   "mcu_constants": {"MCU": "test"}, "last_stats": dict(stats)}
                            for name in trial.MCUS})
        self.status.update({name: {"run_current": trial.BASE_CURRENT,
                                   "hold_current": trial.BASE_CURRENT} for name in trial.DRIVERS})
        self.status.update({"print_stats": {"state": "standby"},
                            "idle_timeout": {"state": "Ready"},
                            "virtual_sdcard": {"is_active": False},
                            "toolhead": {"homed_axes": ""},
                            "configfile": {"settings": {"BDsensor": {}, "shaketune": {}}}})

    def test_reports_all_unsafe_gates_and_preserves_no_switch(self):
        self.status["gcode_button key4"]["state"] = "RELEASED"
        self.status["gcode_button key6"] = {}
        self.status["heater_bed"]["target"] = 40
        self.status["mcu HBB"]["last_stats"] = None
        with (patch.object(trial, "rpc", return_value={"status": self.status}) as request,
              patch.object(trial.time, "sleep") as pause, patch("builtins.print") as report,
              self.assertRaisesRegex(trial.TrialError, "Stationary status checks failed")):
            trial.settled_snapshot(trial.ORIG_SOCK)
        request.assert_called_once()
        pause.assert_not_called()
        report.assert_any_call("Stationary gate:", "gcode_button key4: expected idle-high PRESSED, got RELEASED (low action: home axes)",
                               flush=True)
        report.assert_any_call("Stationary gate:",
                               "gcode_button key6: expected idle-high PRESSED, got UNAVAILABLE (low action: heat extruder)",
                               flush=True)
        report.assert_any_call("Stationary gate:", "heater_bed: heater target is not confirmed zero",
                               flush=True)
        report.assert_any_call("MCU statistics still pending:", "mcu HBB", flush=True)

    def test_ready_before_first_stats_retries_only_pending_sample(self):
        pending = json.loads(json.dumps(self.status))
        pending["mcu"]["last_stats"] = None
        with (patch.object(trial, "rpc", side_effect=[{"status": pending}, {"status": self.status}]),
              patch.object(trial.time, "sleep") as pause, patch("builtins.print")):
            result = trial.settled_snapshot(trial.NEW_SOCK, True)
        pause.assert_called_once_with(0.5)
        self.assertEqual(len(result["comms"]), 4)

    def test_new_original_waits_for_hbb_default_to_settle(self):
        boot = json.loads(json.dumps(self.status))
        for button in trial.BUTTONS:
            boot[button]["state"] = "RELEASED"
        with (patch.object(trial, "rpc", side_effect=[{"status": boot}, {"status": self.status}]),
              patch.object(trial.time, "sleep") as pause, patch("builtins.print")):
            result = trial.settled_snapshot(trial.ORIG_SOCK, fresh_rollback=True)
        pause.assert_called_once_with(0.5)
        self.assertEqual(set(result["buttons"].values()), {"PRESSED"})

    def test_fresh_observer_waits_for_hbb_default_but_rejects_mixed_state(self):
        boot = json.loads(json.dumps(self.status))
        for button in trial.BUTTONS:
            boot[button]["state"] = "RELEASED"
        with (patch.object(trial, "rpc", side_effect=[{"status": boot}, {"status": self.status}]),
              patch.object(trial.time, "sleep") as pause, patch("builtins.print")):
            result = trial.settled_snapshot(trial.NEW_SOCK, True, fresh_observer=True)
        pause.assert_called_once_with(0.5)
        self.assertEqual(set(result["buttons"].values()), {"PRESSED"})
        boot[trial.BUTTONS[0]]["state"] = "PRESSED"
        with (patch.object(trial, "rpc", return_value={"status": boot}),
              patch.object(trial.time, "sleep") as pause, patch("builtins.print"),
              self.assertRaisesRegex(trial.TrialError, "Stationary status checks failed")):
            trial.settled_snapshot(trial.NEW_SOCK, True, fresh_observer=True)
        pause.assert_not_called()

    def test_native_current_checks_run_and_hold_against_parsed_targets(self):
        expected = dict(zip(trial.DRIVERS, ((1.2, .8), (1.1, .7))))
        for name, (run, hold) in expected.items():
            self.status[name].update(run_current=run, hold_current=hold)
        with (patch.object(trial, "rpc", return_value={"status": self.status}),
              patch("builtins.print")):
            trial.snapshot(trial.ORIG_SOCK, True, expected_currents=lambda settings: expected)
            self.status[trial.DRIVERS[0]]["hold_current"] = 1.2
            with self.assertRaisesRegex(trial.TrialError, "Stationary status checks failed"):
                trial.snapshot(trial.ORIG_SOCK, True, expected_currents=lambda settings: expected)

    def test_fresh_native_waits_for_all_released_only_within_startup_window(self):
        boot = json.loads(json.dumps(self.status))
        for button in trial.BUTTONS:
            boot[button]["state"] = "RELEASED"
        with (patch.object(trial, "rpc", side_effect=[{"status": boot}, {"status": self.status}]),
              patch.object(trial.time, "sleep") as pause, patch("builtins.print")):
            result = trial.settled_snapshot(trial.ORIG_SOCK, True, fresh_observer=True)
        pause.assert_called_once_with(0.5)
        self.assertEqual(set(result["buttons"].values()), {"PRESSED"})
        with (patch.object(trial, "rpc", return_value={"status": boot}),
              patch.object(trial.time, "monotonic", side_effect=[0, 4]),
              self.assertRaisesRegex(trial.TelemetryPending, "initialization default")):
            trial.settled_snapshot(trial.ORIG_SOCK, True, fresh_observer=True)
        for change in ({"gcode_button key4": {"state": "PRESSED"}},
                       {"heater_bed": {"target": 40}}):
            with (patch.object(trial, "rpc", return_value={"status": {**boot, **change}}),
                  patch.object(trial.time, "sleep") as pause,
                  self.assertRaisesRegex(trial.TrialError, "Stationary status checks failed")):
                trial.settled_snapshot(trial.ORIG_SOCK, True, fresh_observer=True)
            pause.assert_not_called()

    def test_rollback_hbb_wait_does_not_ignore_mixed_keys_or_other_fault(self):
        boot = json.loads(json.dumps(self.status))
        for button in trial.BUTTONS:
            boot[button]["state"] = "RELEASED"
        for change in ({"gcode_button key4": {"state": "PRESSED"}},
                       {"heater_bed": {"target": 40}}):
            with (patch.object(trial, "rpc", return_value={"status": {**boot, **change}}),
                  patch.object(trial.time, "sleep") as pause, patch("builtins.print"),
                  self.assertRaisesRegex(trial.TrialError, "Stationary status checks failed")):
                trial.settled_snapshot(trial.ORIG_SOCK, fresh_rollback=True)
            pause.assert_not_called()

    def test_incomplete_published_counters_are_not_treated_as_pending(self):
        self.status["mcu"]["last_stats"].pop("receive_seq")
        with (patch.object(trial, "rpc", return_value={"status": self.status}),
              patch.object(trial.time, "sleep") as pause, patch("builtins.print") as report,
              self.assertRaisesRegex(trial.TrialError, "Stationary status checks failed")):
            trial.settled_snapshot(trial.NEW_SOCK, True)
        pause.assert_not_called()
        report.assert_any_call("Stationary gate:", "mcu: controller counters are invalid or incomplete",
                               flush=True)


    def test_legacy_idle_high_requires_approved_config_fingerprint(self):
        self.profile.return_value = False
        with (patch.object(trial, "rpc", return_value={"status": self.status}),
              patch("builtins.print") as report, self.assertRaises(trial.TrialError)):
            trial.snapshot(trial.ORIG_SOCK)
        report.assert_any_call("Stationary gate:",
                               "Effective HBB pins or callback templates differ from the audited profile",
                               flush=True)

    def test_idle_rollback_failure_reports_which_fields_failed(self):
        self.status["idle_timeout"]["state"] = "Printing"
        self.status["print_stats"]["state"] = "printing"
        with (patch.object(trial, "rpc", return_value={"status": self.status}),
              patch("builtins.print") as report,
              self.assertRaisesRegex(trial.TrialError, "Stationary status checks failed")):
            trial.snapshot(trial.ORIG_SOCK, fresh_rollback=True)
        report.assert_any_call(
            "Stationary gate:", "Printer idle state is not confirmed (print_stats='printing', "
            "idle_timeout='Printing', virtual_sd_active=False)", flush=True)

    def test_fresh_rollback_waits_for_idle_timer_with_no_active_print(self):
        boot = json.loads(json.dumps(self.status))
        boot["idle_timeout"]["state"] = "Printing"
        with (patch.object(trial, "rpc", side_effect=[{"status": boot}, {"status": self.status}]),
              patch.object(trial.time, "sleep") as pause):
            trial.settled_snapshot(trial.ORIG_SOCK, fresh_rollback=True)
        pause.assert_called_once_with(0.5)

    def test_fresh_native_waits_for_idle_and_stops_on_unsafe_status(self):
        boot = json.loads(json.dumps(self.status))
        boot["idle_timeout"]["state"] = "Printing"
        with (patch.object(trial, "rpc", side_effect=[{"status": boot}, {"status": self.status}]),
              patch.object(trial.time, "sleep") as pause):
            trial.settled_snapshot(trial.ORIG_SOCK, True, fresh_observer=True)
        pause.assert_called_once_with(0.5)
        with (patch.object(trial, "rpc", return_value={"status": boot}),
              patch.object(trial.time, "monotonic", side_effect=[0, 4]),
              self.assertRaisesRegex(trial.TelemetryPending, "Fresh native")):
            trial.settled_snapshot(trial.ORIG_SOCK, True, fresh_observer=True)
        boot["virtual_sdcard"]["is_active"] = True
        with (patch.object(trial, "rpc", return_value={"status": boot}),
              self.assertRaisesRegex(trial.TrialError, "Stationary status checks failed")):
            trial.snapshot(trial.ORIG_SOCK, True, fresh_observer=True)

    def test_adaptive_repeat_waits_for_motion_timer_and_still_requires_ready(self):
        busy = json.loads(json.dumps(self.status))
        busy["idle_timeout"]["state"] = "Printing"
        with (patch.object(trial, "rpc", side_effect=[{"status": busy}, {"status": self.status}]),
              patch.object(trial.time, "sleep") as pause):
            trial.settled_snapshot(trial.NEW_SOCK, True, after_adaptive_run=True)
        pause.assert_called_once_with(0.5)
        with (patch.object(trial, "rpc", return_value={"status": busy}),
              patch.object(trial.time, "monotonic", side_effect=[0, 4]),
              self.assertRaises(trial.TelemetryPending)):
            trial.settled_snapshot(trial.NEW_SOCK, True, after_adaptive_run=True)
        busy["virtual_sdcard"]["is_active"] = True
        with (patch.object(trial, "rpc", return_value={"status": busy}),
              self.assertRaisesRegex(trial.TrialError, "Stationary status checks failed")):
            trial.snapshot(trial.NEW_SOCK, True, after_adaptive_run=True)

    def test_primary_baseline_is_original_development_only(self):
        self.status["mcu"]["last_stats"]["bytes_invalid"] = 25
        with patch.object(trial, "rpc", return_value={"status": self.status}):
            original = trial.snapshot(trial.ORIG_SOCK, historical_primary=True)
            self.assertEqual(original["comms"]["mcu"]["bytes_invalid"], 25)
            for path, options in ((trial.NEW_SOCK, {"candidate": True, "historical_primary": True}),
                                  (trial.ORIG_SOCK, {"fresh_rollback": True, "historical_primary": True}),
                                  (trial.ORIG_SOCK, {})):
                with self.assertRaisesRegex(trial.TrialError, "Stationary status checks failed"):
                    trial.snapshot(path, **options)

    def test_historical_ebb_count_requires_zero_delta_and_only_on_original(self):
        stats = self.status[trial.EBB36]["last_stats"]
        stats["bytes_invalid"] = 30
        with (patch.object(trial, "rpc", return_value={"status": self.status}), patch("builtins.print")):
            before = trial.snapshot(trial.ORIG_SOCK, False, True)
            stable = trial.snapshot(trial.ORIG_SOCK, False, True)
            trial.compare(before, stable, same_connection=True)
            stats["bytes_invalid"] = 31
            after = trial.snapshot(trial.ORIG_SOCK, False, True)
            with self.assertRaisesRegex(trial.TrialError, "invalid bytes changed"):
                trial.compare(before, after, same_connection=True)
            with self.assertRaises(trial.TrialError):
                trial.snapshot(trial.NEW_SOCK, True, True)

    def test_recent_log_ebb_parser_isolates_controller_counters(self):
        with tempfile.TemporaryDirectory() as root:
            log = Path(root) / "klippy.log"
            log.write_text("Stats 1.0: EBB36: bytes_invalid=0 freq=10 HBB: bytes_invalid=9 freq=8\n"
                           "Stats 2.0: mcu: bytes_invalid=4 freq=9 EBB36: bytes_invalid=30 freq=10\n"
                           "Stats 3.0: EBB36: bytes_invalid=30 freq=10 HBB: bytes_invalid=8 freq=8\n")
            with patch.object(trial, "ORIG_LOG", log), patch("builtins.print") as report:
                trial.ebb_log_summary()
        summary = json.loads(report.call_args.args[1])
        self.assertEqual(summary, {"samples": 3, "first": 0, "last": 30, "recent_changes": [[0, 30]]})


class KlippyTimeoutTest(unittest.TestCase):
    def test_ready_retries_legacy_socket_timeout_and_checks_identity(self):
        info = {"process_id": 25, "klipper_path": str(trial.NEW_SRC),
                "python_path": str(trial.NEW_PY), "config_file": str(trial.NEW_CFG),
                "state": "ready"}
        with (patch.object(trial, "rpc", side_effect=[trial.RPCPending("legacy timeout"), info]) as call,
              patch.object(trial, "property_of", return_value="25"),
              patch.object(trial, "klippy_processes", return_value={25}),
              patch.object(trial.time, "sleep")):
            self.assertEqual(trial.ready(trial.CANDIDATE, trial.NEW_SRC, trial.NEW_PY,
                                         trial.NEW_CFG, trial.NEW_SOCK, 3), 25)
        self.assertEqual(call.call_count, 2)

    def test_socket_timeout_includes_host_and_rpc_method(self):
        with patch.object(trial.socket, "socket") as factory:
            factory.return_value.__enter__.return_value.recv.side_effect = trial.socket.timeout
            with self.assertRaisesRegex(trial.RPCPending, "original Klippy objects/query receive errno=none"):
                trial.rpc(trial.ORIG_SOCK, "objects/query")

    def test_initial_and_rollback_snapshot_retry_timeout_without_restarting(self):
        for path, candidate in ((trial.NEW_SOCK, True), (trial.ORIG_SOCK, False)):
            with ExitStack() as context:
                context.enter_context(self.subTest(candidate=candidate))
                query = context.enter_context(patch.object(
                    trial, "snapshot", side_effect=[trial.RPCPending("timed out"), {}]))
                context.enter_context(patch.object(trial.time, "sleep"))
                service = context.enter_context(patch.object(trial, "systemctl"))
                self.assertEqual(trial.settled_snapshot(path, candidate), {})
                self.assertEqual(query.call_count, 2)
                service.assert_not_called()

    def test_moonraker_retries_socket_timeout_at_each_endpoint(self):
        import io
        server = '{"result":{"klippy_connected":true,"klippy_state":"ready"}}'
        printer = json.dumps({"result": {"process_id": 25, "config_file": str(trial.ORIG_CFG)}})
        with (patch.object(trial.urllib.request, "build_opener") as opener,
              patch.object(trial.time, "sleep")):
            opener.return_value.open.side_effect = [
                trial.socket.timeout(), io.StringIO(server), trial.socket.timeout(),
                io.StringIO(server), io.StringIO(printer),
            ]
            trial.check_moonraker(25, 3)
        self.assertEqual(opener.return_value.open.call_count, 5)


class FailureEvidenceTest(unittest.TestCase):
    def test_capture_is_attempt_scoped_and_preserves_start_and_end(self):
        import subprocess
        import sys

        def execute(program, *args, **kwargs):
            if program.endswith("python3"):
                self.assertTrue(kwargs["as_user"])
                return subprocess.check_output((sys.executable, *args), text=True)
            self.assertIn("@1700000000", args)
            return "Candidate stopped"

        with tempfile.TemporaryDirectory() as root:
            state = Path(root)
            logs = state / "logs"
            logs.mkdir()
            stamp = 1700000000000000000
            (state / "candidate-start").write_text(str(stamp))
            (logs / f"phase3c-{stamp}.log").write_text("Init\n" + "x" * 140000 + "\nExit")
            (logs / "klippy.log").write_text("stale trial")
            with (patch.multiple(trial, STATE=state, STAGED=state),
                  patch.object(trial, "command", side_effect=execute),
                  patch("builtins.print") as report):
                trial.failure_evidence()
        output = " ".join(str(arg) for call in report.call_args_list for arg in call.args)
        for marker in ("Init", "log clipped", "Exit", "Candidate stopped"):
            self.assertIn(marker, output)
        self.assertNotIn("stale trial", output)


class ReadyQueueTest(unittest.TestCase):
    @staticmethod
    def sample(seq, ready_bytes, **changes):
        counters = {"bytes_invalid": 0, "bytes_retransmit": 0, "ready_bytes": 0,
                    "upcoming_bytes": 0, "send_seq": seq, "receive_seq": seq}
        comms = {name: dict(counters) for name in trial.MCUS}
        comms["mcu"].update(ready_bytes=ready_bytes, **changes)
        return {"comms": comms, "identity": {name: "same" for name in trial.MCUS},
                "current": {name: [1.3, 1.3] for name in trial.DRIVERS}}

    def test_reported_pattern_allows_bounded_check_then_verified_drain(self):
        initial, first, second = (self.sample(5015, 0), self.sample(5021, 10),
                                  self.sample(5027, 10))
        self.assertIs(trial.verify_stationary_pair(initial, first, trial.ORIG_SOCK), first)
        drained = self.sample(5028, 0)
        with (patch.object(trial, "snapshot", side_effect=[second, drained]) as capture,
              patch.object(trial.time, "sleep"), patch("builtins.print")):
            self.assertIs(trial.verify_stationary_pair(first, second, trial.ORIG_SOCK,
                                                      historical_ebb=True), drained)
        self.assertEqual(capture.call_count, 2)

    def test_undrained_queue_aborts_even_with_sequence_progress(self):
        with (patch.object(trial, "snapshot", side_effect=[self.sample(seq, 10)
                                                          for seq in range(3, 7)]) as capture,
              patch.object(trial.time, "sleep"), patch("builtins.print")):
            with self.assertRaisesRegex(trial.TrialError, "drain was not observed"):
                trial.verify_stationary_pair(self.sample(1, 10), self.sample(2, 10), trial.ORIG_SOCK)
        self.assertEqual(capture.call_count, 4)

    def test_retransmit_aborts_without_retry_even_with_ready_queue(self):
        with (patch.object(trial, "snapshot") as capture, patch("builtins.print"),
              self.assertRaisesRegex(trial.TrialError, "communication counters")):
            trial.verify_stationary_pair(self.sample(1, 10),
                                         self.sample(2, 10, bytes_retransmit=1), trial.ORIG_SOCK)
        capture.assert_not_called()

    def test_candidate_drain_with_new_invalid_bytes_still_aborts(self):
        with (patch.object(trial, "snapshot", return_value=self.sample(3, 0, bytes_invalid=1)),
              patch.object(trial.time, "sleep"), patch("builtins.print"),
              self.assertRaisesRegex(trial.TrialError, "invalid bytes")):
            trial.verify_stationary_pair(self.sample(1, 10), self.sample(2, 10), trial.NEW_SOCK,
                                         candidate=True)


class UnixSocketBackpressureTest(unittest.TestCase):
    def test_real_full_listener_is_reported_as_pending(self):
        import socket
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "klippy.sock"
            with socket.socket(socket.AF_UNIX) as server, socket.socket(socket.AF_UNIX) as queued:
                server.bind(str(path))
                server.listen(0)
                queued.connect(str(path))
                with self.assertRaisesRegex(trial.RPCPending, "connect errno=11/EAGAIN"):
                    trial.rpc(path, "info")
                with server.accept()[0]:
                    pass

    def test_ready_retries_busy_listener_before_validating_identity(self):
        info = {"process_id": 25, "klipper_path": str(trial.NEW_SRC),
                "python_path": str(trial.NEW_PY), "config_file": str(trial.NEW_CFG),
                "state": "ready"}
        with (patch.object(trial, "rpc", side_effect=[trial.RPCPending("listener busy"), info]) as call,
              patch.object(trial, "property_of", return_value="25"),
              patch.object(trial, "klippy_processes", return_value={25}),
              patch.object(trial.time, "sleep")):
            self.assertEqual(trial.ready(trial.CANDIDATE, trial.NEW_SRC, trial.NEW_PY,
                                         trial.NEW_CFG, trial.NEW_SOCK, 3), 25)
        self.assertEqual(call.call_count, 2)


class StartupLogGateTest(unittest.TestCase):
    def setUp(self):
        self.info = {"process_id": 25, "klipper_path": str(trial.NEW_SRC),
                     "python_path": str(trial.NEW_PY), "config_file": str(trial.NEW_CFG),
                     "state": "ready"}
        self.configured = "\n".join(f"Configured MCU '{name}' (500 moves)"
                                    for name in ("mcu", "CB1", "EBB36", "HBB"))

    def test_native_update_only_recognizes_bounded_pre_ready_button_errors(self):
        trace = "\n".join(trial._HBB_STARTUP) + "\n"
        prefix = self.configured + "\n"
        observed = prefix + trace * 7
        self.assertIsNotNone(trial.startup_progress(observed)[2])
        self.assertEqual(trial.startup_progress(observed, native_update=True)[1:], (True, None))
        for bad in (trace + prefix, observed + trace, observed + "Transition to shutdown state: MCU",
                    prefix + trace.replace("button_callback", "other_callback"),
                    prefix + trace.replace("Printer is not ready", "Printer is shutdown"),
                    prefix + trace.replace("gcode.CommandError:", "ValueError:"),
                    prefix + trace.split("Printer is")[0], observed + "Traceback (most recent call last):"):
            with self.subTest(log=bad[-100:]):
                self.assertIsNotNone(trial.startup_progress(bad, native_update=True)[2])

    def test_native_update_button_exception_still_requires_live_ready(self):
        log = self.configured + "\n" + "\n".join(trial._HBB_STARTUP)
        info = dict(self.info, config_file=str(trial.ORIG_CFG))
        with (patch.object(trial, "read_startup_tail", return_value=log),
              patch.object(trial, "property_of", return_value="25"),
              patch.object(trial, "klippy_processes", return_value={25}),
              patch.object(trial, "rpc", side_effect=[dict(info, state="shutdown"), info])):
            args = (trial.ORIGINAL, trial.NEW_SRC, trial.NEW_PY, trial.ORIG_CFG, trial.ORIG_SOCK, 3)
            with self.assertRaisesRegex(trial.TrialError, "state=shutdown"):
                trial.ready(*args, log=Path("attempt.log"), native_update=True)
            self.assertEqual(trial.ready(*args, log=Path("attempt.log"), native_update=True), 25)

    def test_defers_socket_until_all_mcus_configured_and_retries_with_context(self):
        with (patch.object(trial, "read_startup_tail", side_effect=[
                    "Start printer at now\n===== Config file =====\n=======================\n",
                    self.configured, self.configured]) as log,
              patch.object(trial, "rpc", side_effect=[
                    trial.RPCPending("candidate Klippy info connect errno=11/EAGAIN"), self.info]) as rpc,
              patch.object(trial, "property_of", return_value="25"),
              patch.object(trial, "klippy_processes", return_value={25}),
              patch.object(trial.time, "sleep"), patch("builtins.print") as report):
            self.assertEqual(trial.ready(trial.CANDIDATE, trial.NEW_SRC, trial.NEW_PY, trial.NEW_CFG,
                                         trial.NEW_SOCK, 24, log=Path("attempt.log")), 25)
        self.assertEqual(log.call_count, 3)
        self.assertEqual(rpc.call_count, 2)
        self.assertTrue(any("startup_elapsed=" in call.args[0]
                            and "configured=4/4" in call.args[0] and "errno=11/EAGAIN" in call.args[0]
                            for call in report.call_args_list))

    def test_fatal_traceback_keeps_exception_without_source(self):
        log = ('Traceback (most recent call last):\n  File "private", line 3\n'
               '    private_statement()\nValueError: invalid configuration\n')
        _, allowed, error = trial.startup_progress(log, native_update=True)
        self.assertFalse(allowed)
        self.assertIn("ValueError: invalid configuration", error)
        self.assertNotIn("private", error)

    def test_explicit_config_error_aborts_before_connect(self):
        with (patch.object(trial, "read_startup_tail", return_value="Config error\nTraceback ..."),
              patch.object(trial, "rpc") as rpc, patch.object(trial, "property_of", return_value="25"),
              self.assertRaisesRegex(trial.TrialError, "Config error")):
            trial.ready(trial.CANDIDATE, trial.NEW_SRC, trial.NEW_PY, trial.NEW_CFG,
                        trial.NEW_SOCK, 24, log=Path("attempt.log"))
        rpc.assert_not_called()

    def test_rollback_log_ignores_prior_run_and_config_text(self):
        old = "Start printer at earlier (100.0 10.0)\n" + self.configured
        self.assertEqual(trial.startup_progress(old, since=110.0),
                         ("waiting for current Klippy log", False, None))
        current = ("Start printer at later (111.0 20.0)\n===== Config file =====\n"
                   "Config error\n" + self.configured + "\n=======================\n")
        _, allowed, error = trial.startup_progress(old + "\n" + current, since=110.0)
        self.assertFalse(allowed)
        self.assertIsNone(error)

    def test_permission_error_and_protocol_error_are_fatal(self):
        import errno
        with patch.object(trial.socket, "socket") as factory:
            connection = factory.return_value.__enter__.return_value
            connection.connect.side_effect = PermissionError(errno.EACCES, "denied")
            with self.assertRaisesRegex(trial.TrialError, "connect errno=13/EACCES") as result:
                trial.rpc(trial.NEW_SOCK, "info")
            self.assertNotIsInstance(result.exception, trial.RPCPending)
            connection.connect.side_effect = None
            connection.recv.return_value = b'{"id":2}\x03'
            with self.assertRaisesRegex(trial.TrialError, "Klippy query failed") as result:
                trial.rpc(trial.NEW_SOCK, "info")
            self.assertNotIsInstance(result.exception, trial.RPCPending)
