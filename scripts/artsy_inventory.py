#!/usr/bin/env python3
"""Read-only local inventory. Emit fingerprints, not config or service contents."""

import argparse
import errno
import glob
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess


def digest(data):
    return hashlib.sha256(data).hexdigest()


def command(*args):
    return subprocess.check_output(args, stderr=subprocess.PIPE)


def config_manifest(entry):
    active = set()
    records = []

    def visit(path):
        resolved = path.resolve(strict=True)
        if resolved in active:
            raise ValueError(f"Recursive config include: {path.name}")
        active.add(resolved)
        content = path.read_bytes()
        records.append({"name": path.name, "sha256": digest(content)})
        for pattern in re.findall(r"^\s*\[include\s+([^\]]+)\]", content.decode(), re.M):
            matches = sorted(glob.glob(str(path.parent / pattern.strip())))
            if not matches and not glob.has_magic(pattern):
                raise FileNotFoundError(pattern)
            for match in matches:
                visit(Path(match))
        active.remove(resolved)

    visit(entry)
    return records


def host_source_manifest(root, tracked, untracked):
    """Fingerprint local Python extras and links, including ignored addons."""
    def describe(path, name, ancestors):
        record = {"name": name, "sha256": None}
        link = path.is_symlink()
        try:
            if link:
                record["symlink_target_sha256"] = digest(os.fsencode(os.readlink(path)))
            info = path.stat()
            if stat.S_ISDIR(info.st_mode):
                identity = (info.st_dev, info.st_ino)
                if identity in ancestors:
                    return dict(record, status="link_cycle")
                entries = [
                    describe(child, child.name, ancestors | {identity})
                    for child in sorted(path.iterdir())
                    if child.name not in {".git", "__pycache__"}
                    and child.suffix not in {".pyc", ".pyo"}
                ]
                complete = all(entry["status"] == "ok" for entry in entries)
                tree_hash = digest(json.dumps(entries, sort_keys=True).encode()) if complete else None
                return dict(record, status="ok" if complete else "incomplete",
                            kind="directory", sha256=tree_hash, entries=entries)
            if stat.S_ISREG(info.st_mode):
                return dict(record, status="ok", sha256=digest(path.read_bytes()))
            return dict(record, status="unsupported_type")
        except FileNotFoundError:
            return dict(record, status="missing_target" if link else "missing_file")
        except OSError as error:
            return dict(record, status="link_cycle" if error.errno == errno.ELOOP else "unreadable")

    local = set(untracked)
    return [
        describe(root / name, name, set())
        for name in sorted(set(tracked) | local)
        if (root / name).is_symlink() or (name in local and name.endswith(".py"))
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--klipper", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--service", default="klipper.service")
    args = parser.parse_args()
    root = args.klipper.resolve(strict=True)
    git = lambda *options: command("git", "-C", str(root), *options)
    tracked = os.fsdecode(git("ls-files", "-z", "--", "klippy")).rstrip("\0").split("\0")
    extras = os.fsdecode(git("ls-files", "-z", "--others", "--", "klippy")).rstrip("\0").split("\0")
    manifest = config_manifest(args.config.resolve(strict=True))
    service = command("systemctl", "cat", "--no-pager", "--", args.service)
    invocation = command("systemctl", "show", "--property=ExecStart,Environment,EnvironmentFiles",
                         "--", args.service)
    interpreter = args.python.absolute()
    venv = interpreter.parent.parent
    venv_config = venv / "pyvenv.cfg"
    packages = sorted(venv.glob("lib/python*/site-packages/*.dist-info/METADATA"))
    print(json.dumps({
        "head": git("rev-parse", "HEAD").decode().strip(),
        "tracked_diff_sha256": digest(git("diff", "--binary", "HEAD", "--")),
        "untracked_host_sources": host_source_manifest(root, tracked, extras),
        "config_include_fingerprints": manifest,
        "service_definition_sha256": digest(service),
        "service_invocation_sha256": digest(invocation),
        "python_binary_sha256": digest(interpreter.resolve(strict=True).read_bytes()),
        "venv_config_sha256": digest(venv_config.read_bytes()) if venv_config.is_file() else None,
        "package_metadata": {item.parent.name: digest(item.read_bytes()) for item in packages},
    }, indent=2))


if __name__ == "__main__":
    main()
