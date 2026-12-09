#!/usr/bin/env python3
"""Read-only local inventory. Emit fingerprints, not config or service contents."""

import argparse
import glob
import hashlib
import json
from pathlib import Path
import re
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--klipper", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--service", default="klipper.service")
    args = parser.parse_args()
    root = args.klipper.resolve(strict=True)
    git = lambda *options: command("git", "-C", str(root), *options)
    extras = git("ls-files", "-z", "--others", "--exclude-standard", "--", "klippy").split(b"\0")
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
        "untracked_host_sources": [
            {"name": file.decode(), "sha256": digest((root / file.decode()).read_bytes())}
            for file in extras if file and file.endswith(b".py")
        ],
        "config_include_fingerprints": manifest,
        "service_definition_sha256": digest(service),
        "service_invocation_sha256": digest(invocation),
        "python_binary_sha256": digest(interpreter.resolve(strict=True).read_bytes()),
        "venv_config_sha256": digest(venv_config.read_bytes()) if venv_config.is_file() else None,
        "package_metadata": {item.parent.name: digest(item.read_bytes()) for item in packages},
    }, indent=2))


if __name__ == "__main__":
    main()
