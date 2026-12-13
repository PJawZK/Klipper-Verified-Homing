#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Read-only source compatibility assessment. No installation or service changes."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

TARGET = "c9559fa04ec6b11fb1a9a1610903546319fcf310"
FILES = {
    "klippy/toolhead.py": "5f122435660d90e1beb38b3c3c39b80d36d0e419",
    "klippy/extras/homing.py": "445cccae19be2e771979b19c9b56457500a0b46d",
    "klippy/kinematics/corexy.py": "7d074ae63ab5f6294dd53ec6924683fc571d152f",
    "klippy/stepper.py": "538a5e82633c15f57be928653cc8cf789f74302b",
    "klippy/extras/tmc.py": "eccafa72716a57963121b5567f6045b3fe9635e2",
    "klippy/extras/tmc_uart.py": "fa0d62626653fc07f81fb0a85386dff9408e2f02",
    "klippy/extras/virtual_sdcard.py": "01489ebe8aaf0f294cfec40895cb03b7f63998fa",
    "klippy/gcode.py": "f18bde12dca9c62e026ada493c99d8929a366191",
}


def git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], check=True, capture_output=True,
        text=True, timeout=15).stdout.strip()


def blob_hash(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def inspect_source(root):
    root = Path(root).expanduser().resolve()
    revision = git(root, "rev-parse", "HEAD")
    if Path(git(root, "rev-parse", "--show-toplevel")).resolve() != root:
        raise ValueError("Select the Klipper repository root")
    files = {}
    for name, expected in FILES.items():
        path = root / name
        actual = blob_hash(path.read_bytes()) if path.is_file() else None
        files[name] = {"expected": expected, "actual": actual, "matches": actual == expected}
    changes = git(root, "status", "--porcelain", "--untracked-files=all")
    recognized = revision == TARGET and all(item["matches"] for item in files.values())
    return {
        "source": str(root), "revision": revision, "target": TARGET,
        "recognized_baseline": recognized,
        "working_tree_changes": changes.splitlines(),
        "reviewed_files": files,
        "install_supported": False,
        "state": "baseline_recognized" if recognized else "review_required",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Klipper Git repository root")
    args = parser.parse_args()
    try:
        report = inspect_source(args.source)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, "Compatibility inspection failed: " + str(error) + "\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["recognized_baseline"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
