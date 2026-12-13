"""Rehearse the installed receipt migration on a disposable legacy core."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import artsy_native_install as worker

PIN = Path(sys.argv.pop(1)).resolve()


class UpdateTest(unittest.TestCase):
    def test_expected_current_uses_pinned_klipper_quantization(self):
        settings = {name: dict(run_current=run, hold_current=hold, sense_resistor=.11)
                    for name, run, hold in zip(worker.checks.DRIVERS, (1.3, .7), (2., .4))}
        with (patch.object(worker.checks, "NEW_SRC", PIN),
              patch.object(worker.checks, "NEW_PY", Path(sys.executable)),
              patch.object(worker, "as_owner", worker.action)):
            targets = worker.native_current_targets(settings, True)
        x, y = (targets[name] for name in worker.checks.DRIVERS)
        self.assertAlmostEqual(x[0], 1.3054279037290106)
        self.assertEqual(x[0], x[1])
        self.assertAlmostEqual(y[0], .7037072293539198)
        self.assertLess(y[1], y[0])

    def test_interruption_update_and_full_reversal(self):
        with tempfile.TemporaryDirectory() as directory:
            source, original, job = [Path(directory, name) for name in ("source", "original", "job")]
            for folder in (source, original, job):
                folder.mkdir()
            legacy, native = worker.PATCHES
            shutil.copyfile(ROOT / "patches" / legacy, original / legacy)
            shutil.copyfile(ROOT / "patches" / native, job / native)
            (original / native).write_bytes((job / native).read_bytes().split(
                b"--- a/klippy/extras/homing.py")[0])
            paths = worker.checks.PHASE4A_CORE
            for path in paths:
                (source / path).parent.mkdir(parents=True, exist_ok=True)
                (source / path).write_bytes(subprocess.check_output(
                    ["git", "-C", PIN, "show", "HEAD:" + path]))
            states = []
            for name in (None, legacy, native):
                if name:
                    worker.apply_patch(source, original / name, owner=False)
                states.append({p: worker.digest(source / p) for p in paths})
            helper = source / "klippy/chelper/c_helper.so"
            helper.parent.mkdir()
            helper.write_bytes(b"unchanged")
            for name, module in zip(worker.MODULES, ("extras/verified_homing.py",
                                                     "scripts/artsy_phase4a_observer.py",
                                                     "offline/verified_homing.py")):
                shutil.copyfile(ROOT / module, job / name)
            for path in worker.MODULES.values():
                (source / path).write_bytes(b"installed")
            receipt = original / "source-hashes.json"
            receipt.write_text(json.dumps(dict(
                states=states, patches={p: worker.digest(original / p) for p in worker.PATCHES},
                helper=worker.digest(helper), helper_mtime=helper.stat().st_mtime_ns,
                modules={p: worker.digest(source / p) for p in worker.MODULES.values()})))
            prior = receipt.read_bytes()
            with patch.object(worker.checks, "NEW_SRC", source), patch.object(worker, "as_owner", worker.action):
                worker.prepare_update(job, original)
                core = source / worker.HOMING
                core.write_bytes(b"unexpected drift")
                with self.assertRaises(worker.checks.TrialError):
                    worker.replace_update(job, original)
                core.write_bytes((job / "new-homing").read_bytes())
                worker.replace_update(job, original, reverse=True)
                self.assertEqual(receipt.read_bytes(), prior)
                worker.replace_update(job, original)
                self.assertEqual(worker.digest(core), worker.NEW_HOMING)
                for name, path in worker.MODULES.items():
                    self.assertEqual(worker.digest(source / path), worker.digest(job / name))
                worker.replace_update(job, original, reverse=True)
                self.assertEqual(receipt.read_bytes(), prior)
                for path in worker.MODULES.values():
                    self.assertEqual((source / path).read_bytes(), b"installed")
                worker.replace_update(job, original)
                worker.restore_stage(original)
                self.assertEqual({p: worker.digest(source / p) for p in paths}, states[0])

    def test_g28_update_rehearses_accepted_receipt_and_reverses(self):
        with tempfile.TemporaryDirectory() as directory:
            source, original, job = [Path(directory, name) for name in ("source", "original", "job")]
            for folder in (source, original, job):
                folder.mkdir()
            for name in worker.PATCHES:
                shutil.copyfile(ROOT / "patches" / name, original / name)
            for name in worker.G28_PATCHES:
                shutil.copyfile(ROOT / "patches" / name, job / name)
            paths = [*worker.checks.PHASE4A_CORE, worker.OVERRIDE]
            for path in paths:
                target = source / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(subprocess.check_output(["git", "-C", PIN, "show", "HEAD:" + path]))
            base = {path: worker.digest(source / path) for path in paths}
            states = []
            for name in (None, *worker.PATCHES):
                if name:
                    worker.apply_patch(source, original / name, owner=False)
                states.append({path: worker.digest(source / path) for path in worker.checks.PHASE4A_CORE})
            helper = source / "klippy/chelper/c_helper.so"
            helper.parent.mkdir()
            helper.write_bytes(b"unchanged")
            for name, module in zip(worker.G28_MODULES, (
                    "extras/verified_homing.py", "scripts/artsy_phase4a_observer.py",
                    "offline/verified_homing.py", "extras/verified_homing_reachability.py")):
                shutil.copyfile(ROOT / module, job / name)
            for path in worker.MODULES.values():
                (source / path).write_bytes(b"previous")
            receipt = original / "source-hashes.json"
            receipt.write_text(json.dumps(dict(
                states=states, patches={p: worker.digest(original / p) for p in worker.PATCHES},
                helper=worker.digest(helper), helper_mtime=helper.stat().st_mtime_ns,
                modules={p: worker.digest(source / p) for p in worker.MODULES.values()})))
            prior = receipt.read_bytes()
            new_module = source / worker.G28_MODULES[worker.REACHABILITY]
            with patch.object(worker.checks, "NEW_SRC", source), patch.object(worker, "as_owner", worker.action):
                worker.prepare_update(job, original)
                new_module.write_bytes((job / worker.REACHABILITY).read_bytes())
                worker.replace_update(job, original, reverse=True)
                self.assertFalse(new_module.exists())
                self.assertEqual(receipt.read_bytes(), prior)
                worker.replace_update(job, original)
                self.assertTrue(new_module.is_file())
                worker.replace_update(job, original, reverse=True)
                self.assertFalse(new_module.exists())
                self.assertEqual(receipt.read_bytes(), prior)
                worker.replace_update(job, original)
                accepted_receipt = receipt.read_bytes()
                accepted = {path: worker.digest(source / path)
                            for path in [*paths, *worker.G28_MODULES.values()]}
                idle_job = Path(directory, "idle-job")
                idle_job.mkdir()
                shutil.copyfile(ROOT / "patches" / worker.IDLE_PATCH, idle_job / worker.IDLE_PATCH)
                for name in worker.G28_MODULES:
                    shutil.copyfile(job / name, idle_job / name)
                worker.prepare_update(idle_job, original)
                # Rehearse a stop after replacing only toolhead.py.
                toolhead = source / worker.TOOLHEAD
                toolhead.write_bytes((idle_job / "new-toolhead.py").read_bytes())
                worker.replace_update(idle_job, original, reverse=True)
                self.assertEqual(receipt.read_bytes(), accepted_receipt)
                self.assertEqual({path: worker.digest(source / path) for path in accepted}, accepted)
                worker.replace_update(idle_job, original)
                self.assertEqual(worker.digest(toolhead), worker.IDLE_TOOLHEAD)
                worker.replace_update(idle_job, original, reverse=True)
                self.assertEqual(receipt.read_bytes(), accepted_receipt)
                self.assertEqual({path: worker.digest(source / path) for path in accepted}, accepted)
                worker.replace_update(idle_job, original)
                self.assertEqual({path: worker.digest(source / path) for path in accepted},
                                 {**accepted, worker.TOOLHEAD: worker.IDLE_TOOLHEAD})
                worker.restore_stage(original)
                self.assertFalse(new_module.exists())
                self.assertEqual({p: worker.digest(source / p) for p in paths}, base)


if __name__ == "__main__":
    unittest.main()
