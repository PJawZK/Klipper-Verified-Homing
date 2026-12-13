import json
import os
from subprocess import TimeoutExpired
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import artsy_native_install as installer


CONFIG_TEXT = """[include Macros/mainsail.cfg]
[stepper_x]
position_max: 249.5 # original
[stepper_z]
position_max: 235.1
[extruder]
nozzle_diameter: 0.6
"""
AUTOSAVE = "#*# <---------------------- SAVE_CONFIG ---------------------->\n#*# [probe]\n#*# z_offset = 0.2\n"


class NativeConfigTest(unittest.TestCase):
    def test_only_reviewed_changes_and_autosave_placement(self):
        result = installer.edit_config(CONFIG_TEXT + AUTOSAVE)
        self.assertIn("position_max: 237.0 # original", result)
        self.assertIn("[include Macros/mainsail.cfg]", result)
        self.assertTrue(result.endswith(AUTOSAVE))
        self.assertLess(result.index("[verified_homing]"), result.index(AUTOSAVE))
        self.assertNotIn("_reference:", result)
        for option, value in installer.OPTIONS.items():
            self.assertIn(f"{option}: {value}", result)

    def test_unreviewed_settings_require_reconciliation(self):
        for old, new in (("235.1", "241"), ("0.6", "0.4"), ("249.5", "240")):
            with self.subTest(value=new), self.assertRaises(installer.checks.TrialError):
                installer.edit_config(CONFIG_TEXT.replace(old, new))
        with self.assertRaises(installer.checks.TrialError):
            installer.edit_config(installer.edit_config(CONFIG_TEXT))

    def test_patch_and_parser_timeout_name_the_operation_without_logging_payload(self):
        expired = TimeoutExpired(["private argument"], 35)
        with patch.object(installer.subprocess, "run", side_effect=expired):
            with self.assertRaisesRegex(installer.checks.TrialError, "^apply reviewed patch timed out after 12s$"):
                installer.as_owner("/usr/bin/git", "apply", "/private", deadline=12,
                                   operation="apply reviewed patch")
            with self.assertRaisesRegex(installer.checks.TrialError, "^parse proposed config timed out after 35s$"):
                installer.parsed_config(Path("/private"), b"private config", proposed=True)

    def test_includes_or_macro_changes_fail_closed(self):
        running = {"stepper_x": {"position_max": "249.5"}, "stepper_z": {"position_max": "235.1"},
                   "extruder": {"nozzle_diameter": "0.4"}, "gcode_macro test": {"gcode": "STATUS"}}
        disk = {k: v.copy() for k, v in running.items()}
        disk["extruder"]["nozzle_diameter"] = "0.6"
        installer.compare_live_config(disk, running)
        disk["gcode_macro test"]["gcode"] = "G28"
        with self.assertRaisesRegex(installer.checks.TrialError, "include graph"):
            installer.compare_live_config(disk, running)


    def test_only_template_matched_shaketune_macros_are_reconciled(self):
        with TemporaryDirectory() as directory:
            template = Path(directory) / "dummy_macros.cfg"
            template.write_text("[gcode_macro EXAMPLE]\ndescription: dummy\ngcode:\n  _EXAMPLE\n")
            name = "gcode_macro example"
            running = {"shaketune": {}, name: {"description": "UI description", "gcode": "\n_EXAMPLE"}}
            macros = installer.shaketune_runtime_macros(running, template)
            self.assertEqual(installer.with_runtime_macros({"shaketune": {}}, macros), running)
            with self.assertRaisesRegex(installer.checks.TrialError, "collides"):
                installer.with_runtime_macros(running, macros)
            running[name]["gcode"] = "G28"
            with self.assertRaisesRegex(installer.checks.TrialError, "Unexpected Shake&Tune"):
                installer.shaketune_runtime_macros(running, template)
            running["shaketune"]["show_macros_in_webui"] = "false"
            self.assertEqual(installer.shaketune_runtime_macros(running, template), {})


class NativeRollbackTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        job = root / ("a" * 32)
        job.mkdir()
        (job / "original.cfg").write_text(CONFIG_TEXT)
        (job / "original-mode.json").write_text(f"[384, {os.getuid()}, {os.getgid()}]")
        (job / "native-dropin.txt").write_text("[Service]\n")
        (job / "launch-ready").touch()
        (job / "cutover-armed").touch()
        self.job = job
        self.config = root / "printer.cfg"
        self.config.write_text("candidate or later SAVE_CONFIG contents\n")
        self.drop = root / "native.conf"
        self.drop.write_text("[Service]\n")
        self.receipt = root / "transaction"
        self.receipt.write_text(job.name)
        self.mask = root / "trial.service"
        self.mask.symlink_to("/dev/null")
        ctx = patch.multiple(installer, ROOT=root, CONFIG=self.config, DROP=self.drop,
                             RECEIPT=self.receipt, SUPERVISOR_MASK=self.mask)
        ctx.start()
        self.addCleanup(ctx.stop)

    def test_update_compares_saved_references_without_replacing_config(self):
        (self.job / "installed").touch()
        original = self.config.read_bytes()
        state = ({"verified_homing": {"x_reference": "273.425"}}, {}, {"mcu": "same"})
        saved = {"x": 273.425, "y": 240.8125}
        for after in (saved, dict(saved, y=None)):
            job = self.job.parent / ("b" * 32 if after == saved else "c" * 32)
            job.mkdir()
            with (patch.object(installer.checks, "ready", return_value=15),
                  patch.object(installer, "idle_state", return_value=state),
                  patch.object(installer, "verify_frontend", side_effect=[saved, after]) as frontend,
                  patch.object(installer, "prepare_update"), patch.object(installer, "stop_native"),
                  patch.object(installer, "replace_update"), patch.object(installer, "check_installed"),
                  patch.object(installer, "start", return_value=16),
                  patch.object(installer, "replace_config") as replace_config):
                if after == saved:
                    installer.update_native(job)
                else:
                    with self.assertRaisesRegex(installer.checks.TrialError, "Saved calibration"):
                        installer.update_native(job)
                self.assertEqual(frontend.call_count, 2)
                self.assertTrue(all(call.kwargs["updating"] for call in frontend.call_args_list))
                replace_config.assert_not_called()
                self.assertEqual(self.config.read_bytes(), original)
                self.assertEqual(self.receipt.read_text(), self.job.name)

    def test_update_startup_failure_uses_persisted_policy_and_calibration_on_rollback(self):
        (self.job / "installed").touch()
        job = self.job.parent / ("e" * 32)
        job.mkdir()
        original = self.config.read_bytes()
        policy = {"homing_order": "yx", "require_clearance": True}
        state = ({"verified_homing_reachability": policy},
                 {"verified_homing_reachability": policy}, {"mcu": ["version", "build", {}]})
        saved = {"g28": {"g28_mode": "policy", "g28_axes": "xy"}, "x": 273.425, "y": 240.8125}
        with (patch.object(installer.checks, "ready", return_value=15),
              patch.object(installer.checks, "stopped", return_value=True),
              patch.object(installer, "idle_state", return_value=state),
              patch.object(installer, "verify_frontend", return_value=saved) as frontend,
              patch.object(installer, "prepare_update"), patch.object(installer, "stop_native"),
              patch.object(installer, "replace_update") as replace,
              patch.object(installer, "check_installed"),
              patch.object(installer, "start", side_effect=[installer.checks.TrialError("startup failed"), 16])):
            with self.assertRaisesRegex(installer.checks.TrialError, "startup failed"):
                installer.update_native(job)
            installer.update_native(job, recover=True)
        self.assertEqual([call.kwargs["reverse"] for call in replace.call_args_list], [False, True])
        self.assertEqual([call.args[0] for call in frontend.call_args_list], [15, 16])
        self.assertEqual(self.config.read_bytes(), original)
        self.assertEqual(self.receipt.read_text(), self.job.name)

    def test_failed_install_restores_live_file_only_after_candidate_stops(self):
        changes = []

        def ctl(*args, **kwargs):
            changes.append(args[0])
            if args[0] == "stop":
                self.assertIn("candidate", self.config.read_text())

        with (patch.object(installer.checks, "systemctl", side_effect=ctl),
              patch.object(installer.checks, "property_of", return_value="masked"),
              patch.object(installer.checks, "stopped", return_value=True),
              patch.object(installer.checks, "klippy_processes", return_value=set()),
              patch.object(installer, "start", return_value=42),
              patch.object(installer.checks, "check_moonraker") as moonraker):
            installer.rollback(self.job, automatic=True)
        self.assertEqual(changes, ["stop", "daemon-reload", "daemon-reload"])
        self.assertFalse(self.mask.is_symlink())
        self.assertEqual(self.config.read_text(), CONFIG_TEXT)
        self.assertFalse(self.drop.exists())
        self.assertFalse(self.receipt.exists())
        self.assertIn("SAVE_CONFIG", (self.job / "config-before-rollback.cfg").read_text())
        moonraker.assert_called_once_with(42, 25)

    def test_candidate_stop_failure_keeps_receipt_and_does_not_restore(self):
        with (patch.object(installer.checks, "systemctl"),
              patch.object(installer.checks, "stopped", return_value=False),
              patch.object(installer, "start") as start,
              self.assertRaisesRegex(installer.checks.TrialError, "stop unconfirmed")):
            installer.rollback(self.job, automatic=True)
        self.assertIn("candidate", self.config.read_text())
        self.assertTrue(self.drop.exists())
        self.assertTrue(self.receipt.exists())
        start.assert_not_called()

    def test_install_checks_normal_restart_and_keeps_same_config_path(self):
        self.receipt.unlink()
        self.drop.unlink()
        self.mask.unlink()
        self.config.write_text(CONFIG_TEXT)
        self.job.joinpath("installed").unlink(missing_ok=True)
        source = self.config.parent / "new-source"
        helper = source / "klippy/chelper/c_helper.so"
        helper.parent.mkdir(parents=True)
        helper.touch()
        (self.job / "source-hashes.json").write_text(json.dumps({
            "helper": installer.digest(helper), "helper_mtime": helper.stat().st_mtime_ns}))
        running = {"extruder": {"nozzle_diameter": "0.6"}}
        settings = {"bdsensor": {}, "shaketune": {},
                    "virtual_sdcard": {"path": str(self.config.parent.parent / "gcodes")}}
        expected = {"verified_homing": installer.OPTIONS, "stepper_x": {"position_max": "237.0"}}
        effective = {**settings, "stepper_x": {"position_max": 237.},
                     "stepper_z": {"position_max": 235.1}, "extruder": {"nozzle_diameter": 0.6}}
        changes = []

        def ctl(*args, **kwargs):
            changes.append(args[0])
            return "original unit contents"

        with (patch.object(installer, "baseline", return_value=8),
              patch.object(installer, "idle_state", side_effect=[
                  (running, settings, "MCUs"), (running, settings, "MCUs"),
                  (expected, effective, "MCUs"), (expected, effective, "MCUs")]),
              patch.object(installer, "unload_supervisor"),
              patch.object(installer, "stage", return_value=source),
              patch.object(installer, "compare_live_config"),
              patch.object(installer, "shaketune_runtime_macros", return_value={}),
              patch.object(installer, "parsed_config", side_effect=[running, expected]),
              patch.object(installer.checks, "systemctl", side_effect=ctl),
              patch.object(installer.checks, "property_of", return_value="masked"),
              patch.object(installer.checks, "stopped", return_value=True),
              patch.object(installer.checks, "klippy_processes", return_value=set()),
              patch.object(installer, "start", return_value=20),
              patch.object(installer.checks, "ready", return_value=21),
              patch.object(installer, "verify_frontend", return_value=100.) as frontend):
            installer.install(self.job)
        self.assertEqual(changes, ["cat", "daemon-reload", "stop", "daemon-reload"])
        self.assertIn(str(self.config), self.drop.read_text())
        self.assertIn(str(installer.SOCKET), self.drop.read_text())
        self.assertIn("[verified_homing]", self.config.read_text())
        self.assertEqual((self.job / "original.cfg").read_text(), CONFIG_TEXT)
        self.assertTrue((self.job / "installed").exists())
        self.assertTrue(frontend.call_args_list[0].kwargs["restart"])
        self.assertEqual(frontend.call_args_list[1].args[0], 21)

    def test_committed_cutover_is_left_running_by_pid_one(self):
        (self.job / "installed").touch()
        with patch.object(installer.checks, "systemctl") as ctl:
            installer.rollback(self.job, automatic=True)
        ctl.assert_not_called()
        self.assertTrue(self.receipt.exists())


    def test_pre_cutover_failure_reverses_stage_without_restarting_original(self):
        (self.job / "cutover-armed").unlink()
        with (patch.object(installer, "baseline"),
              patch.object(installer, "restore_stage") as restore,
              patch.object(installer.checks, "systemctl") as ctl):
            installer.rollback(self.job, automatic=True)
        restore.assert_called_once_with(self.job)
        ctl.assert_called_once_with("daemon-reload")
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.mask.is_symlink())


class StageRollbackTest(unittest.TestCase):
    def test_retained_failed_supervisor_unloads_before_masking(self):
        with (patch.object(installer.checks, "stopped", return_value=True),
              patch.object(installer.checks, "property_of",
                           side_effect=["0", "failed", "loaded", "not-found"]),
              patch.object(installer.checks, "systemctl") as ctl,
              patch.object(installer.time, "sleep")):
            installer.unload_supervisor()
        ctl.assert_called_once_with("reset-failed", installer.checks.SUPERVISOR)

    def test_experimental_supervisor_cannot_submit_or_read_staged_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            mask = root / "supervisor.service"
            mask.symlink_to("/dev/null")
            with (patch.multiple(installer.checks, STATE=root / "trial", NATIVE_MASK=mask),
                  patch.object(installer.checks, "start_supervisor") as start,
                  patch.object(installer.checks, "check_inputs") as check_inputs):
                with self.assertRaisesRegex(installer.checks.TrialError, "Native installation owns"):
                    installer.checks.submit("unused", "attempt")
                with self.assertRaisesRegex(installer.checks.TrialError, "Native installation owns"):
                    installer.checks.switch()
            start.assert_not_called()
            check_inputs.assert_not_called()

    def test_reverse_patch_stack_removes_only_matching_modules(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            job = folder / "job"
            job.mkdir()
            source = folder / "stage"
            source.mkdir()
            file = source / "tracked.py"
            states = []
            for value in ("old", "intermediate", "new"):
                file.write_text(value + "\n")
                states.append({file.name: installer.digest(file)})
            digest = {}
            for name, old, new in zip(installer.PATCHES, ("old", "intermediate"),
                                      ("intermediate", "new")):
                patch_path = job / name
                patch_path.write_text(f"--- a/tracked.py\n+++ b/tracked.py\n@@ -1 +1 @@\n-{old}\n+{new}\n")
                digest[name] = installer.digest(patch_path)
            module = source / "added.py"
            module.write_text("reviewed")
            (job / "source-hashes.json").write_text(json.dumps({
                "states": states, "patches": digest,
                "modules": {module.name: installer.digest(module)},
            }))
            with (patch.object(installer.checks, "NEW_SRC", source),
                  patch.object(installer, "as_owner", side_effect=lambda *a, **k:
                               installer.action(*map(str, a), **k))):
                module.write_text("unexpected edit")
                with self.assertRaisesRegex(installer.checks.TrialError, "Staged module differs"):
                    installer.restore_stage(job)
                self.assertEqual(file.read_text(), "new\n")
                module.write_text("reviewed")
                installer.restore_stage(job)
                installer.restore_stage(job)
            self.assertEqual(file.read_text(), "old\n")
            self.assertFalse(module.exists())
