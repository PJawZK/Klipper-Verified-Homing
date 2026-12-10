# Phase 3B.2 — Prepare Artsy's inactive candidate

> Staging and static verification are complete. For the sole remaining owner-run config check, use the [single JZ-Main block and final evidence review](PHASE_3B2_ARTSY_FINAL_VALIDATION.md). The earlier staging commands are retained as history.

## Recorded stationary acceptance

Phase 3B.1 passed on the original Klipper host, based on the owner's reported results. The named post-UART JSON was unavailable for independent inspection during this review.

| Driver | IFCNT before | GCONF | IFCNT after |
| --- | ---: | --- | ---: |
| X | 10 | `0x000001C4` | 10 |
| Y | 10 | `0x000001C4` | 10 |

Both registers decoded to `en_spreadcycle=1`, `pdn_disable=1`, `mstep_reg_select=1`, and `multistep_filt=1`. All six reads succeeded. The owner reported unchanged XY motor phase offsets and host-reported run and hold currents of 1.3054279037290106 A for each driver. Across all four controllers, retransmit counts did not increase, invalid bytes remained zero, send and receive sequence counters matched, and no bytes were pending in the captured snapshot. This establishes the original-host read baseline. Candidate startup, UART writes, restoration and stop acknowledgement remain separate gates.

Reviewed bases are legacy `ae67559aa4f24dc2049fb4df97b55817b29e87cd`, upstream `ed194cce88eb92cc1141b2765c9106768921c190`, and deployment evidence `0b12e0c7e30957c9e59151c19aa05a300b0d70dd`. Only the legacy core is staged for Artsy. Keep experimental commands out of its config and leave file-output admission unchanged.

## 1. Collect and verify a private rollback snapshot

Run these blocks as `biqu` on Artsy in the same Bash session, with the original service running and the printer idle. The blocks only read the original installation and write under a new private directory. Keep the bundle on private storage and copy it to a second private medium before authorizing a service switch. The service, config and add-on contents can contain private values. Check free space first.

```bash
set -euo pipefail
umask 077
test "$(id -un)" = biqu
test "$HOME" = /home/biqu
df -h "$HOME"
ROOT=$(mktemp -d "$HOME/kvh-3b2.XXXXXXXX")
SNAP="$ROOT/snapshot"
mkdir "$SNAP"
ORIG="$HOME/klipper"
VENV="$HOME/klippy-env"
DATA="$HOME/printer_data"
UNIT=klipper.service
PID=$(systemctl show "$UNIT" -p MainPID --value)
test "$PID" -gt 0
systemctl cat "$UNIT" > "$SNAP/unit.txt"
systemctl show "$UNIT" -p FragmentPath -p DropInPaths -p ExecStart \
  -p WorkingDirectory -p EnvironmentFiles -p User -p Group -p SupplementaryGroups \
  -p UMask -p MainPID -p UnitFileState > "$SNAP/unit-properties.txt"
cp "/proc/$PID/cmdline" "$SNAP/process.argv"
readlink -e "/proc/$PID/exe" > "$SNAP/process.exe"
id > "$SNAP/account.txt"
"$VENV/bin/python" -B -m pip --disable-pip-version-check freeze --all \
  > "$SNAP/packages.txt"
git -C "$ORIG" rev-parse HEAD > "$SNAP/klipper-head.txt"
git -C "$ORIG" diff --binary HEAD > "$SNAP/klipper.diff"
test "$(cat "$SNAP/klipper-head.txt")" = 87ac69363aecd51c282999f8bf0f5c3513f58ed2
test ! -s "$SNAP/klipper.diff"
test "$(systemctl show "$UNIT" -p FragmentPath --value)" = /etc/systemd/system/klipper.service
test -z "$(systemctl show "$UNIT" -p DropInPaths --value)"
printf '%s\0' "$VENV/bin/python" "$ORIG/klippy/klippy.py" "$DATA/config/printer.cfg" \
  -I "$DATA/comms/klippy.serial" -l "$DATA/logs/klippy.log" \
  -a "$DATA/comms/klippy.sock" > "$SNAP/expected.argv"
cmp "$SNAP/expected.argv" "$SNAP/process.argv"
printf '%s\n' "$ORIG" "$VENV" "$DATA/config" "$DATA/systemd/klipper.env" \
  /etc/systemd/system/klipper.service "$(cat "$SNAP/process.exe")" > "$SNAP/paths.txt"
for path in "$DATA/config/Macros/mainsail.cfg" "$ORIG/klippy/extras/BDsensor.py" \
            "$ORIG/klippy/extras/shaketune"; do
  realpath -e -- "$path" >> "$SNAP/paths.txt"
done
find "$ORIG" "$VENV" "$DATA/config" -type l -printf '%p -> %l\n' \
  > "$SNAP/links.txt"
printf 'Private staging directory %s\n' "$ROOT"
```

Review `paths.txt`, `links.txt`, active launch arguments and config privately before archiving. Add one absolute path per line to `paths.txt` for every required external file or source directory, and any intermediate external symlink in a link chain. Inspect symlinks in external trees too. Follow includes recursively from `printer.cfg`, including wildcard matches and the saved config block. Review config-dependent paths, including `save_variables`, virtual SD, ShakeTune output, and shell-command macros. Review `git worktree` metadata and any external Git object stores, plus the active environment file for anything beyond `KLIPPER_ARGS`. Include any required original state file outside the config tree. Preserve the broken shell-command link as a symlink already inside the original source tree. Its missing target is recorded in the link audit. The original host's G-code directory is untouched and outside this software rollback unless the owner explicitly adds it as private data. Never add device nodes, sockets or active log files to the archive.

```bash
sort -u "$SNAP/paths.txt" | sed 's#^/##' > "$SNAP/archive.paths"
tar -C / --acls --xattrs --numeric-owner --verbatim-files-from \
  -cpf "$SNAP/original.tar" -T "$SNAP/archive.paths"
(cd "$SNAP" && sha256sum original.tar > original.tar.sha256)
tar -C / --acls --xattrs --numeric-owner -df "$SNAP/original.tar"
test "$PID" = "$(systemctl show "$UNIT" -p MainPID --value)"
mkdir "$ROOT/restore-rehearsal"
tar -C "$ROOT/restore-rehearsal" --no-same-owner --acls --xattrs -xpf "$SNAP/original.tar"
cmp "$ORIG/klippy/klippy.py" "$ROOT/restore-rehearsal$ORIG/klippy/klippy.py"
find "$ROOT/restore-rehearsal" -name gcode_shell_command.py -type l -exec readlink {} \;
```

Prepare these two repositories on the build workstation, where network access is expected. Transfer them privately into the staging root indicated above. The branch names locate the history and the commit checks establish the reviewed content.

```bash
git clone --bare --single-branch --branch codex/phase-3a-stop-response-legacy \
  https://github.com/PJawZK/klipper_jz.git klipper_jz.git
git --git-dir=klipper_jz.git cat-file -e ae67559aa4f24dc2049fb4df97b55817b29e87cd^{commit}
git clone --no-checkout --single-branch --branch codex/phase-3a-artsy-evidence \
  https://github.com/PJawZK/Klipper-Verified-Homing.git verified-homing
git -C verified-homing checkout --detach 0b12e0c7e30957c9e59151c19aa05a300b0d70dd
```

With the reviewed extension checkout in `$ROOT/verified-homing` and the private Phase 3A inventory in `$ROOT/Artsy-Inventory.json`, compare the previously fingerprinted inputs. Record changes and resolve them before proceeding. The inventory tool checks its supported path set. A recursive include and external path audit is still required.

```bash
test "$(git -C "$ROOT/verified-homing" rev-parse HEAD)" = 0b12e0c7e30957c9e59151c19aa05a300b0d70dd
"$VENV/bin/python" -B "$ROOT/verified-homing/scripts/artsy_inventory.py" \
  --klipper "$ORIG" --python "$VENV/bin/python" --config "$DATA/config/printer.cfg" \
  --service "$UNIT" > "$SNAP/inventory.json"
jq -S '{head,tracked_diff_sha256,config_include_fingerprints,untracked_host_sources,
        package_metadata,python_binary_sha256,venv_config_sha256}' \
  "$ROOT/Artsy-Inventory.json" > "$SNAP/expected-fingerprints.json"
jq -S '{head,tracked_diff_sha256,config_include_fingerprints,untracked_host_sources,
        package_metadata,python_binary_sha256,venv_config_sha256}' \
  "$SNAP/inventory.json" > "$SNAP/observed-fingerprints.json"
diff -u "$SNAP/expected-fingerprints.json" "$SNAP/observed-fingerprints.json"
dpkg-query -W > "$SNAP/debian-packages.txt"
```

If `jq` is unavailable on Artsy, perform the private JSON comparison on the build workstation. The retained system package list records runtime prerequisites and helps rehearsal. It makes no system changes.

Check archived ownership and symlink text against the original. A live file change reported by `tar`, unresolved required target, unreadable file or path drift blocks this procedure until reconciled. The scratch extraction validates readability without running the restored venv. Its original absolute location is part of the rollback contract. Do not extract this archive over the live filesystem. Ordinary rollback after a later approved switch needs no file restoration because staging leaves the original tree, venv and service intact. After stopping the candidate and confirming that its process and MCU handles are gone, start only the original unit under the separately approved rollback plan. Verify the original argv, original Moonraker socket, all four MCU identities and ready state. If original files were independently damaged, restore only the identified paths after reviewing the archive, ownership and links, with the service stopped and separate owner authorization for repair.

## 2. Build the exact Python environment

Use Debian 11 ARM64 and Python 3.9.2. The following pins reproduce the recorded versioned distributions and agree with the reviewed legacy runtime requirements on Python 3.9. Debian's `pkg_resources-0.0.0` metadata is a system shim. The fresh venv uses `setuptools==44.1.1` for `pkg_resources`. Verify actual import resolution. Diff the collected environment against the list and resolve drift before continuing.

```text
aenum==3.1.15
cffi==1.14.6
contourpy==1.2.0
cycler==0.12.1
fonttools==4.45.1
gitdb==4.0.11
GitPython==3.1.41
greenlet==2.0.2
importlib_resources==6.4.4
Jinja2==2.11.3
kiwisolver==1.4.5
MarkupSafe==1.1.1
matplotlib==3.8.2
numpy==1.26.2
packaging==23.2
Pillow==10.1.0
pip==24.2
pycparser==2.21
pyparsing==3.1.1
pyserial==3.4
python-can==3.3.4
python-dateutil==2.8.2
PyWavelets==1.6.0
scipy==1.11.4
setuptools==44.1.1
six==1.16.0
smmap==5.0.1
wheel==0.34.2
wrapt==1.16.0
zipp==3.20.0
```

Save the block as `pins.txt`. On the matching ARM64 build machine, use a reviewed pip to download the wheels. A cross-target resolver found wheels for 29 pins and verified that PyPI supplies `python-can==3.3.4` as a source archive only. Build that package off Artsy with the pinned setuptools and wheel. The commands below run in an empty private build directory containing `pins.txt`.

```bash
set -euo pipefail
mkdir wheels
sed '/^python-can==/d' pins.txt > binary-pins.txt
python3.9 -m pip download --only-binary=:all: --dest wheels -r binary-pins.txt
curl -fsSLo python-can-3.3.4.tar.gz \
  https://files.pythonhosted.org/packages/97/dd/5e5ae96db41ba57dde127e0600c3d324239ed692e167296c5fdb992cbf41/python-can-3.3.4.tar.gz
printf '%s  %s\n' 2d3c223b7adc4dd46ce258d4a33b7e0dbb6c339e002faa40ee4a69d5fdce9449 \
  python-can-3.3.4.tar.gz | sha256sum -c
python3.9 -m venv wheel-build
wheel-build/bin/python -m pip install --no-index --find-links wheels \
  pip==24.2 setuptools==44.1.1 wheel==0.34.2
wheel-build/bin/python -m pip wheel --no-deps --no-build-isolation --no-index \
  --wheel-dir wheels ./python-can-3.3.4.tar.gz
python3.9 - <<'PY_LOCK' > requirements.lock
import hashlib
from pathlib import Path
import re

def normalize(name):
    return re.sub(r"[-_.]+", "-", name).lower()

wheels = {}
for path in Path("wheels").glob("*.whl"):
    name, version, _ = path.name.split("-", 2)
    key = (normalize(name), version)
    if key in wheels:
        raise SystemExit(f"Duplicate wheel for {key}")
    wheels[key] = path

for pin in Path("pins.txt").read_text().splitlines():
    name, version = pin.split("==", 1)
    path = wheels.pop((normalize(name), version))
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    print(f"{pin} --hash=sha256:{digest}")
if wheels:
    raise SystemExit(f"Unexpected wheels: {sorted(wheels)}")
PY_LOCK
```

Record provenance and review each wheel before distributing the lock and wheel directory into `$ROOT` privately. Metadata hashes from the inventory are unsuitable for wheel verification. If the matching builder lacks a wheel for any other pin, resolve that exact source and its build-time dependencies off Artsy before proceeding. This workflow requires no OS package update on Artsy. If the stock Python cannot create a venv or the installed native runtime cannot load a reviewed wheel, stop.

```bash
. /etc/os-release
test "$ID:$VERSION_ID:$(uname -m)" = debian:11:aarch64
PY=/usr/bin/python3.9
"$PY" -B -c 'import sys; assert sys.version_info[:3] == (3, 9, 2)'
C="$ROOT/candidate"
mkdir -p "$C"/{addons,comms,logs,gcodes,config,unit}
"$PY" -m venv "$C/venv"
"$C/venv/bin/python" -m pip --disable-pip-version-check install \
  --no-index --only-binary=:all: --find-links "$ROOT/wheels" --require-hashes \
  -r "$ROOT/requirements.lock"
"$C/venv/bin/python" -m pip check
"$C/venv/bin/python" -m pip freeze --all > "$C/packages.txt"
"$C/venv/bin/python" -B -c 'import _cffi_backend, greenlet, serial, can, jinja2, pkg_resources, numpy, scipy, matplotlib, pywt, PIL, git'
```

Compare all normalized names and versions in `$C/packages.txt` to the pins. Verify Klippy's native helper toolchain on the matching build host with the candidate checkout and the reviewed output architecture and linkage. Missing native prerequisites or unexpected library dependencies block preparation. A successful pip install alone does not establish exact ShakeTune compatibility.

## 3. Stage and audit the candidate

Prepare a private local Git mirror `$ROOT/klipper_jz.git` containing the reviewed legacy commit. If staging takes place on a later date or after an owner change, repeat the snapshot checks before copying. The inventory tool from the reviewed extension checkout can compare resolved BDsensor and nested ShakeTune source hashes and include fingerprints to the Phase 3A inventory. Review bytes in the original before staging and verify the corresponding staged files before modifying candidate-only settings. Preserve case and module layout.

```bash
LEGACY=ae67559aa4f24dc2049fb4df97b55817b29e87cd
git clone --no-local --no-checkout "$ROOT/klipper_jz.git" "$C/klipper"
git -C "$C/klipper" checkout --detach "$LEGACY"
test "$(git -C "$C/klipper" rev-parse HEAD)" = "$LEGACY"
cp -a "$DATA/config/." "$C/config/"
M="$C/config/Macros/mainsail.cfg"
test -f "$DATA/config/Macros/mainsail.cfg"
test ! -L "$C/config/Macros"
test ! -L "$C/config"
if test -L "$M"; then unlink "$M"; fi
cp -pL "$DATA/config/Macros/mainsail.cfg" "$M"
EXTRAS="$C/klipper/klippy/extras"
test ! -e "$EXTRAS/BDsensor.py" && test ! -L "$EXTRAS/BDsensor.py"
test ! -e "$EXTRAS/shaketune" && test ! -L "$EXTRAS/shaketune"
cp -pL "$ORIG/klippy/extras/BDsensor.py" "$EXTRAS/BDsensor.py"
cp -a "$(realpath -e "$ORIG/klippy/extras/shaketune")" "$C/addons/shaketune"
ln -s ../../../addons/shaketune "$EXTRAS/shaketune"
cmp "$DATA/config/Macros/mainsail.cfg" "$M"
cmp "$ORIG/klippy/extras/BDsensor.py" "$EXTRAS/BDsensor.py"
test "$(realpath -e "$EXTRAS/shaketune")" = "$C/addons/shaketune"
find "$C/config" "$C/addons" -type l -printf '%p -> %l\n'
grep -RniE 'RUN_SHELL_COMMAND|\[gcode_shell_command|initial_duration|^\[include|^path:|^filename:|folder:|~/|/home/' \
  "$C/config" || test "$?" -eq 1
```

Resolve each remaining candidate symlink and included file. Before changing candidate-only paths, compare a recursive file/directory/hash manifest of the private ShakeTune target to the staged copy. Review link targets separately and confirm nested modules import from the candidate. Keep every referenced config and add-on source within the candidate tree. Replace external references with reviewed private copies and preserve their relative include structure. An unexplained broken link or transitive dependency blocks the stage. In candidate-only config, set `[virtual_sdcard] path` to `$C/gcodes` expanded to its absolute path. Redirect any persistent macro state and ShakeTune output to private candidate-local paths. Preserve existing MCU serial/CAN identities and firmware. Review elapsed timers, BDsensor connect/ready callbacks, ShakeTune hooks, button handlers, and any startup macros or sensor/heater actions for side effects. Keep the candidate G-code directory empty. If a startup action could move, heat or actuate hardware, stop before authorizing startup and separately review the needed candidate-only configuration. Omit the broken add-on link only after checking the effective configuration and macros for callers.

Run the exact ShakeTune and BDsensor import/config checks in a hardware-free matching environment with the copied dependencies and stock Klipper helper. Verify candidate-only changes using a private diff against the copied snapshot and record the results. A compatible build host can use the repo's isolated file-output fixture without opening Artsy devices. Live device paths in copied configs must never be opened by a rehearsal.

## 4. Render an inactive service and review the diagnostic route

Create a private review copy. The fresh service name, log, API socket and input PTY keep Moonraker and the original paths out of the candidate. `Restart=no` avoids a retry after failure. The original service is not edited or disabled. Do not install the unit, reload systemd, or run its command in this phase.

```bash
cat > "$C/unit/klipper-kvh-artsy.service" <<EOF_UNIT
[Unit]
Description=Artsy Klipper stationary candidate

[Service]
Type=simple
User=biqu
WorkingDirectory=$C/klipper
UMask=0077
Restart=no
ExecStart=$C/venv/bin/python $C/klipper/klippy/klippy.py $C/config/printer.cfg -I $C/comms/klippy.serial -l $C/logs/klippy.log -a $C/comms/klippy.sock
EOF_UNIT
systemd-analyze verify "$C/unit/klipper-kvh-artsy.service"
test -x "$C/venv/bin/python"
test -r "$C/klipper/klippy/klippy.py"
test -r "$C/config/printer.cfg"
test -w "$C/comms" && test -w "$C/logs"
test ! -e "$C/comms/klippy.sock" && test ! -e "$C/comms/klippy.serial"
namei -l "$C/venv/bin/python" "$C/config/printer.cfg" "$C/comms" "$C/logs"
test "$PID" = "$(systemctl show "$UNIT" -p MainPID --value)"
```

Review the effective original service account/groups, device ownership and actual controller identifiers with `id biqu`, `stat -L` on the inventoried device paths, and read-only interface status for any CAN links. The candidate runs with the same account. Verify directory traversal, candidate-only writes and exclusive ownership of paths. Check the original environment file for required settings besides `KLIPPER_ARGS` before signing off on the candidate unit. If needed, copy only reviewed environment values into a private candidate file. The candidate argv is explicit and independent of the original environment file.

For a later approved startup use the candidate's owner-local Unix socket. The following probe sends only Klippy API `info`, `objects/list`, and `objects/query` requests. The socket is an administrative API with other methods available, so keep the containing directory private and do not forward or proxy it. Keep the existing Moonraker routing untouched. The operator must have an independently available emergency stop path before starting.

```bash
"$C/venv/bin/python" - "$C/comms/klippy.sock" <<'PY'
import json
import socket
import sys

with socket.socket(socket.AF_UNIX) as sock:
    sock.settimeout(3)
    sock.connect(sys.argv[1])
    reader = sock.makefile("rb")
    objects = dict.fromkeys((
        "mcu", "mcu CB1", "mcu EBB36", "mcu HBB",
        "tmc2209 stepper_x", "tmc2209 stepper_y",
    ))
    requests = (("info", {}), ("objects/list", {}),
                ("objects/query", {"objects": objects}))
    for number, (method, params) in enumerate(requests, 1):
        message = {"id": number, "method": method, "params": params}
        sock.sendall(json.dumps(message).encode() + b"\x03")
        frame = bytearray()
        while True:
            byte = reader.read(1)
            if not byte:
                raise SystemExit("Klippy disconnected")
            if byte == b"\x03":
                break
            frame.extend(byte)
        reply = json.loads(frame)
        if reply.get("id") != number or "error" in reply or "result" not in reply:
            raise SystemExit(f"Unexpected Klippy reply: {reply}")
        print(json.dumps(reply["result"], indent=2))
PY
```

## 5. Subsequent stationary startup gate

- Require owner approval of the staged diff, verified snapshot and rollback rehearsal, exact ARM64 dependency and add-on checks, startup side-effect review, service isolation and emergency access. Normal Klippy startup can configure MCUs and write driver registers. A stationary candidate startup requires its own authorization even with an empty print queue. This phase performs no candidate startup or register writes.
- Immediately before a later switch, confirm the printer is in a safe stationary state and no jobs or macros are queued. Confirm the original host has fully stopped, nothing can restart it during the trial, and all its controller handles are released. Permit exactly one Klippy host to access the MCUs. The existing Moonraker route can temporarily report Klippy unavailable. Leave its configuration alone.
- Observe candidate logs from the separate path, then query the private socket. Require all four expected controller identities, clean identify/configure and ready state, expected add-on load and no physical actuation. Compare to the original stationary baseline. A candidate startup can reset sequence counters and reinitialize driver registers, so compare deltas within a connection. Do not require the original IFCNT count of 10 across startup. If separately authorized, bracket each read-only candidate GCONF query with IFCNT reads and require stable counts within each bracket.
- Stop and roll back on unexpected startup action, controller loss/reset, protocol or addon/config failure, timeout, unexplained retransmit growth, invalid bytes, a retained send backlog, unexpected effective current or GCONF, or interference with the original paths. No automatic retry. Reconfirm original readiness after rollback and keep the motion gate closed.


## Offline verification of this procedure

The cross-target CPython 3.9.2 ARM64 resolver downloaded 29 compatible binary pins and completed an offline hash-locked dry run for all 30 pins after the `python-can` pure Python wheel was built on x86_64/Python 3.9.25. A scratch archive rehearsal preserved an external Mainsail file and ShakeTune tree, their links and the unresolved shell-command link. The local socket probe passed against a framed-response fixture. The cloud systemd runtime directory was read-only, so `systemd-analyze verify` must still run on the staging host. Actual ARM64 imports, exact add-on rehearsal, original-file snapshot and unit permissions remain owner-run checks. Artsy was untouched.
