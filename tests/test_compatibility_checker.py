"""Read-only installer compatibility checks against disposable Git repositories."""
import hashlib
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from installer import check_compatibility as checker


class CompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        self.files = {}
        for name in checker.FILES:
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            data = ("# fixture " + name + "\n").encode()
            path.write_bytes(data)
            self.files[name] = self.git("hash-object", name)
        self.git("add", ".")
        self.git("commit", "-qm", "Fixture")
        self.revision = self.git("rev-parse", "HEAD")

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.root), *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def inspect(self):
        with patch.object(checker, "TARGET", self.revision), patch.object(checker, "FILES", self.files):
            return checker.inspect_source(self.root)

    def test_hash_matches_git(self):
        for name, expected in self.files.items():
            self.assertEqual(checker.blob_hash((self.root / name).read_bytes()), expected)

    def test_recognized_is_not_install_supported(self):
        report = self.inspect()
        self.assertTrue(report["recognized_baseline"])
        self.assertFalse(report["install_supported"])
        self.assertEqual(report["working_tree_changes"], [])
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_modified_reviewed_source(self):
        name = next(iter(self.files))
        (self.root / name).write_text("changed")
        report = self.inspect()
        self.assertFalse(report["recognized_baseline"])
        self.assertFalse(report["reviewed_files"][name]["matches"])
        self.assertTrue(report["working_tree_changes"])
        self.assertEqual((self.root / name).read_text(), "changed")

    def test_missing_source(self):
        name = next(iter(self.files))
        (self.root / name).unlink()
        report = self.inspect()
        self.assertIsNone(report["reviewed_files"][name]["actual"])
        self.assertFalse(report["recognized_baseline"])

    def test_untracked_extension_is_reported(self):
        (self.root / "klippy/extras/custom.py").write_text("# custom")
        report = self.inspect()
        self.assertIn("?? klippy/extras/custom.py", report["working_tree_changes"])
        self.assertFalse(report["install_supported"])

    def test_wrong_revision(self):
        self.git("commit", "--allow-empty", "-qm", "Different revision")
        self.assertFalse(self.inspect()["recognized_baseline"])

    def test_not_repository_root(self):
        with self.assertRaises(ValueError):
            checker.inspect_source(self.root / "klippy")


if __name__ == "__main__":
    unittest.main()
