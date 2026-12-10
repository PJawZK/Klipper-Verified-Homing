import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.artsy_inventory import digest, host_source_manifest


class ArtsyInventoryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.extras = self.root / "klippy/extras"
        self.extras.mkdir(parents=True)

    def test_missing_target_does_not_hide_other_sources(self):
        broken = self.extras / "gcode_shell_command.py"
        broken.symlink_to("/example/private/missing.py")
        (self.extras / "probe.py").write_bytes(b"fixture")
        records = host_source_manifest(self.root, (), [
            "klippy/extras/gcode_shell_command.py", "klippy/extras/probe.py"])
        self.assertEqual(records[0]["status"], "missing_target")
        self.assertIsNone(records[0]["sha256"])
        self.assertNotIn("/example/private", str(records))
        self.assertEqual(records[1]["sha256"], digest(b"fixture"))
        self.assertTrue(broken.is_symlink())

    def test_ignored_directory_link_is_discovered_and_fingerprinted(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / ".gitignore").write_text("klippy/extras/shaketune\n")
        package = self.root / "addon"
        package.mkdir()
        source = package / "core.py"
        source.write_bytes(b"first")
        (package / "data.json").write_bytes(b"{}")
        (self.extras / "shaketune").symlink_to(package, target_is_directory=True)
        paths = subprocess.check_output(
            ["git", "-C", str(self.root), "ls-files", "-z", "--others", "--", "klippy"]
        ).decode().strip("\0").split("\0")

        first, = host_source_manifest(self.root, (), paths)
        self.assertEqual(first["kind"], "directory")
        self.assertEqual([entry["name"] for entry in first["entries"]], ["core.py", "data.json"])
        source.write_bytes(b"second")
        second, = host_source_manifest(self.root, (), paths)
        self.assertNotEqual(first["sha256"], second["sha256"])

    def test_directory_cycle_and_nested_missing_link_mark_tree_incomplete(self):
        package = self.root / "addon"
        package.mkdir()
        (package / "cycle").symlink_to(package, target_is_directory=True)
        (package / "missing.py").symlink_to("missing-target")
        (self.extras / "addon").symlink_to(package, target_is_directory=True)
        record, = host_source_manifest(self.root, (), ["klippy/extras/addon"])
        self.assertEqual(record["status"], "incomplete")
        self.assertIsNone(record["sha256"])
        self.assertEqual([item["status"] for item in record["entries"]],
                         ["link_cycle", "missing_target"])
