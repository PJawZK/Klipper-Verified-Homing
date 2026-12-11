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

    def test_copy_and_parser_timeout_name_the_operation_without_logging_payload(self):
        expired = TimeoutExpired(["private argument"], 35)
        with patch.object(installer.subprocess, "run", side_effect=expired):
            with self.assertRaisesRegex(installer.checks.TrialError, "^clone pinned local Klipper repository timed out after 90s$"):
                installer.as_owner("/usr/bin/git", "clone", "/private", deadline=90,
                                   operation="clone pinned local Klipper repository")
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
        self.job = job
        self.config = root / "printer.cfg"
        self.config.write_text("candidate or later SAVE_CONFIG contents\n")
        self.drop = root / "native.conf"
        self.drop.write_text("[Service]\n")
        self.receipt = root / "transaction"
        self.receipt.write_text(job.name)
        ctx = patch.multiple(installer, ROOT=root, CONFIG=self.config, DROP=self.drop, RECEIPT=self.receipt)
        ctx.start()
        self.addCleanup(ctx.stop)

    def test_failed_install_restores_live_file_only_after_candidate_stops(self):
        changes = []

        def ctl(*args, **kwargs):
            changes.append(args[0])
            if args[0] == "stop":
                self.assertIn("candidate", self.config.read_text())

        with (patch.object(installer.checks, "systemctl", side_effect=ctl),
              patch.object(installer.checks, "stopped", return_value=True),
              patch.object(installer.checks, "klippy_processes", return_value=set()),
              patch.object(installer, "start", return_value=42),
              patch.object(installer.checks, "check_moonraker") as moonraker):
            installer.rollback(self.job, automatic=True)
        self.assertEqual(changes, ["stop", "daemon-reload"])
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
        self.config.write_text(CONFIG_TEXT)
        self.job.joinpath("installed").unlink(missing_ok=True)
        source = self.config.parent / "new-source"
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
              patch.object(installer, "stage", return_value=source),
              patch.object(installer, "compare_live_config"),
              patch.object(installer, "parsed_config", side_effect=[running, expected]),
              patch.object(installer.checks, "systemctl", side_effect=ctl),
              patch.object(installer.checks, "stopped", return_value=True),
              patch.object(installer.checks, "klippy_processes", return_value=set()),
              patch.object(installer, "start", return_value=20),
              patch.object(installer.checks, "ready", return_value=21),
              patch.object(installer, "verify_frontend", return_value=100.) as frontend):
            installer.install(self.job)
        self.assertEqual(changes, ["cat", "stop", "daemon-reload"])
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
