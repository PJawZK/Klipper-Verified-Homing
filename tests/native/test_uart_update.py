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


if __name__ == "__main__":
    unittest.main()
