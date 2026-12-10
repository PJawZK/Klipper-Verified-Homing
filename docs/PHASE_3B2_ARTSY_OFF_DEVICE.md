# Phase 3B.2 — Off-device configuration rehearsal

**Use an isolated off-device container for the remaining configuration load.** The owner probe exited 2 because Artsy lacks Bubblewrap. It never loaded the candidate or accessed live hardware. Original Klipper PID was 1116 before and after. Keep the original host and candidate service state intact.

The owner identified the original ShakeTune checkout as `66f5e32e4c8930afab278fcd898b47c227cc464c` (`v4.1.0-1-g66f5e32`). The original build-output dictionary and Phase 3A retained primary dictionary were byte-identical. The previously uploaded primary dictionary independently hashes to `26793e80784b6b85f49a7e85201bc538bf87f45fa71dd97cb2940abc7fa44cfb`. This adds provenance for the retained files. The deployed-identity and auxiliary-fixture limits in the [final validation report](PHASE_3B2_ARTSY_FINAL_VALIDATION.md) still apply.

## Exact configuration rehearsal result

**Pass.** The private archive contained 29 hashed inputs. All hashes and regular-file membership checks passed, and the manifest recorded PID 1116 before and after plus the reviewed legacy commit. The reviewed BDsensor hash matched. Of 25 staged ShakeTune files, 24 matched the public base byte for byte. `shaketune_config.py` differed only by the two reviewed source and log path assignments. The loaded Python source tree fingerprint was `95b71f34e73957f8415a96ea5bd2e79cd931f278ef58f7ff2b9e639f5a071fbf`.

The exact staged printer config and both includes loaded in the isolated Debian 13 x86_64/Python 3.9.25 container on legacy Klippy `ae67559aa4f24dc2049fb4df97b55817b29e87cd`. The loader completed unused-option validation, ran the exact BDsensor and ShakeTune constructors, found four file-output MCU objects, and checked effective virtual SD plus all three ShakeTune paths. It remained in startup state before MCU identification. No reactor loop, MCU transport, G-code, service or physical hardware was used. The existing native x86 helper was reused after verifying matching helper source bytes. Fresh x86 wheels for the versioned dependencies were installed into private scratch. The existing Artsy Debian 11 ARM64/Python 3.9.2 environment remains separate acceptance evidence.

Phase 3B.2 is complete for offline configuration and static readiness. The [stationary startup and rollback proposal](PHASE_3C_ARTSY_STATIONARY_TRIAL.md) is the next approval gate. The export recipe below is retained for reproducibility. The exact archive is already available privately.

## Why this rehearsal

The existing uploads contain the original archived BDsensor and config plus hashes and excerpts from staging. They lack the complete staged include graph, resolved Mainsail bytes and exact candidate ShakeTune tree. Fetching the identified public ShakeTune commit helps review behavior but cannot attest the patched staged tree or the final include precedence.

The reviewed legacy Klippy and its existing x86_64/Python 3.9.25 runtime passed a native synthetic CoreXY pre-identify load inside a read-only container with no network, no device passthrough, no host runtime sockets and a private temporary filesystem. The rehearsal checked that only loopback was present, serial device paths and the CB1 endpoint were absent, and no MCU output file opened. Klippy used its normal configuration loader and remained in startup state with the reactor idle. This verifies the isolation mechanism and loader path. The exact candidate subsequently passed using the exported inputs.

Use the same isolation for the exact inputs. The maintainer verifies the archive manifest and member hashes before importing code. Reconstruct the staged path layout in scratch, keep the exact config files and add-on bytes unchanged, link ShakeTune through the candidate extras directory, and use the exact legacy Klipper pin `ae67559aa4f24dc2049fb4df97b55817b29e87cd`. Mount only the scratch candidate tree, an architecture-compatible prebuilt Klippy helper/runtime, and [the offline config loader](../scripts/artsy_offline_config.py). Use a read-only root and candidate bind, private `/tmp`, unprivileged user, `--network=none --cap-drop=ALL --security-opt=no-new-privileges`, and no passed devices, sockets or original-host directories. Use the same candidate absolute mount path as the config and pre-create its empty scratch output directories. Run the loader with that mount path as its argument and with scratch cache directories. Never call `reactor.run()`, `Printer._connect()` or any G-code. A prebuilt host helper avoids a compile during the test.

An x86_64 run checks Klippy's include and option handling, exact add-on source and constructor paths. It leaves ARM64 ABI and platform-specific behavior to the already collected Artsy environment, native helper, import and unit evidence. Keep those results distinct. For architecture-specific failures that require reproducing the exact ARM64 runtime, use an isolated Debian 11 ARM64 runner with the reviewed dependency set. Do not copy or execute the Artsy venv on x86_64. ARM64 container emulation on x86_64 would add a QEMU/binfmt dependency and still would not reproduce attached hardware. It is unnecessary for this gate.

## ShakeTune review at the reported commit

- `shaketune.py:46–53` reads and passes `result_folder` explicitly. The known staged nonempty candidate-local value bypasses the constructor's original-home option default. `shaketune_config.py:29–31` has the separate `RESULTS_BASE_FOLDER` as a Python argument default. This call supplies an argument, so that fallback is unused here. Confirm the effective result directory through the exact loaded object as well as the parsed option.
- `shaketune.py` registers measurement commands and can load `dummy_macros.cfg` during construction. The export includes that file and the package's image asset. Inspection of the public revision found no Klippy ready/connect event registration within ShakeTune. The staged-source comparison is still required.
- `commands/accelerometer.py:61` uses `/tmp/shaketune-{name}.csv` from the measurement workflow. The config load never calls it. Shared temporary names and cleanup remain a concern before authorizing ShakeTune measurements. The stationary startup plan keeps those commands unused.
- `shaketune_config.py:51+` discovers display version from the package's Git metadata when commands or graph generation ask for it. Copied trees can report `unknown`; retain the original commit provenance and compare exported package contents to the public tree plus the reviewed path-only change.

## One Bash block on Fedora JZ-Main

Paste this entire block into a terminal on JZ-Main. Enter the existing SSH destination if it differs from `biqu@Artsy`. It reads only the needed staged config and add-on files, checks the original PID before and after, and streams a single private archive directly to the desktop. It runs no Klippy code on Artsy. Upload the resulting archive directly and keep it outside public repositories. This archive contains exact private configuration and should be shared only in this review.

```bash
(
set -euo pipefail
umask 077
read -r -p 'Artsy SSH destination [biqu@Artsy]: ' target
target=${target:-biqu@Artsy}
[[ $target =~ ^[[:alnum:]_][[:alnum:]_.@-]*$ ]] || { echo 'Use an existing SSH alias or user@hostname.' >&2; exit 1; }
desktop=$(xdg-user-dir DESKTOP 2>/dev/null || true)
desktop=${desktop:-"$HOME/Desktop"}
test -d "$desktop"
partial=$(mktemp "$desktop/.Artsy-Phase-3B2-Off-Device.XXXXXXXX")
trap 'rm -f -- "$partial"' EXIT
ssh -T -o StrictHostKeyChecking=yes -- "$target" 'python3 -I -B -' >"$partial" <<'PY_EXPORT'
from configparser import RawConfigParser
import glob
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

root = Path.home() / "KVH-Preparation/Phase-3B2/candidate"
config = root / "config"
shake = root / "addons/shaketune"
legacy = "ae67559aa4f24dc2049fb4df97b55817b29e87cd"
entries = {}
total = 0

def output(*argv):
    return subprocess.check_output(argv, text=True).strip()

def pid():
    return output("systemctl", "show", "klipper.service", "-p", "MainPID", "--value")

def collect(path, boundary):
    global total
    path = Path(os.path.abspath(path))
    target = path.resolve(strict=True)
    if not path.is_relative_to(boundary) or not target.is_relative_to(boundary):
        raise SystemExit("Required file resolves outside the staged input tree")
    if not target.is_file():
        raise SystemExit("Required input is not a regular file")
    name = str(path.relative_to(root))
    if name not in entries:
        limit = 8 * 1024 * 1024 - total
        with target.open("rb") as source:
            data = source.read(limit + 1)
        if len(data) > limit:
            raise SystemExit("Small export size ceiling exceeded")
        entries[name] = data
        total += len(data)
    return entries[name]

def includes(path, active):
    path = Path(os.path.abspath(path))
    if path in active:
        raise SystemExit("Recursive staged configuration include")
    data = collect(path, config).decode()
    for line in data.splitlines():
        section = RawConfigParser.SECTCRE.match(line.split("#", 1)[0])
        if section and section["header"].startswith("include "):
            pattern = os.path.abspath(path.parent / section["header"][8:].strip())
            if not Path(pattern).is_relative_to(config):
                raise SystemExit("Configuration include outside staged config")
            matches = sorted(glob.glob(pattern))
            if not matches and not glob.has_magic(pattern):
                raise SystemExit("Required configuration include missing")
            for item in matches:
                includes(Path(item), active | {path})

before = pid()
if before != "1116":
    raise SystemExit("Original Klipper PID differs from accepted evidence")
if output("git", "-C", str(root / "klipper"), "rev-parse", "HEAD") != legacy:
    raise SystemExit("Unexpected staged Klipper revision")
includes(config / "printer.cfg", set())
extras = root / "klipper/klippy/extras"
bd = collect(extras / "BDsensor.py", extras)
if hashlib.sha256(bd).hexdigest() != "6e5f53975d51f0c6d774fe641104932c522066a9e2c7a0bfc7faf2816e95033e":
    raise SystemExit("BDsensor differs from reviewed source")
if (extras / "shaketune").resolve(strict=True) != shake or not shake.is_dir():
    raise SystemExit("Unexpected staged ShakeTune link")
for parent, dirs, files in os.walk(shake):
    dirs[:] = sorted(d for d in dirs if d not in {"__pycache__", ".git"})
    if any((Path(parent) / d).is_symlink() for d in dirs):
        raise SystemExit("Unexpected nested ShakeTune directory link")
    for filename in sorted(files):
        path = Path(parent) / filename
        if path.suffix in {".py", ".cfg", ".png"}:
            collect(path, shake)
        elif path.suffix != ".pyc":
            raise SystemExit("Unreviewed ShakeTune package file type")
for name in ("__init__.py", "shaketune_config.py", "dummy_macros.cfg"):
    if f"addons/shaketune/{name}" not in entries:
        raise SystemExit("Incomplete staged ShakeTune package")
after = pid()
if after != before:
    raise SystemExit("Original Klipper PID changed during export")
entries["manifest.json"] = json.dumps({
    "candidate_path": str(root),
    "legacy_commit": legacy,
    "original_pid_before": before,
    "original_pid_after": after,
    "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in entries.items()},
}, sort_keys=True, indent=2).encode() + b"\n"
with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz") as archive:
    for name, data in sorted(entries.items()):
        member = tarfile.TarInfo(name)
        member.mode = 0o600
        member.size = len(data)
        archive.addfile(member, io.BytesIO(data))
PY_EXPORT
tar -tzf "$partial" >/dev/null
out="$desktop/Artsy-Phase-3B2-Off-Device-$(date +%Y%m%d-%H%M%S)-$$.tar.gz"
mv -- "$partial" "$out"
printf 'Upload this private archive: %s\n' "$out"
)
```

The archive excludes the venv, Git directories, firmware, logs, service files and backups. If it cannot be produced, leave the original installation unchanged. The successful exact load and comparison close that prerequisite for a separately approved stationary startup. Existing rollback preparation remains valid.

The Bash export was tested with an SSH surrogate, the public ShakeTune package and the archived BDsensor source. The fixture produced one desktop archive, preserved recursive include content and package assets, verified member hashes, and rejected an external symlink without leaving a partial archive.
