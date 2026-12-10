# Phase 3B.2 — Final offline validation and stationary startup gate

## Evidence accepted

The owner upload records a successful final static check (SSH exit 0). The original service stayed active at PID 1116 and its four checked inputs (printer config, resolved Mainsail include, Artsy macros and BDsensor) matched. The candidate runs the reviewed legacy commit `ae67559aa4f24dc2049fb4df97b55817b29e87cd`. The candidate-only ShakeTune patch resolves Klipper source and logs from the staged package location, and the reported resolutions select the candidate directories. Both virtual SD declarations point to the candidate G-code directory. ShakeTune's explicit result folder is candidate-local. The shown unit uses separate candidate paths and `Restart=no`. The unrelated legacy audio-unit warning did not change the reported exit status. Backup, dependency installation, native compilation and static diagnostics are complete per the owner. Reuse those results.

The upload ends with **hardware-free configuration loading pending**. It contains excerpts and paths, so the exact staged ShakeTune code cannot be loaded from the upload. The remaining test runs the exact staged Klippy configuration loader, including normal includes, option consumption and add-on constructors, then stops before the identify/connect/ready events. It uses no G-code, API socket or hardware transport. This is native config-loading evidence, separate from a file-output connection or a stationary live startup.

## Retained dictionaries and auxiliary fixtures

The upload lists the Phase 3A retained primary dictionary and a second `out/klipper.dict` under the original tree. The test compares their hashes and classifies both by their `MCU` constant. A filename or MCU family alone is insufficient deployment provenance. Earlier evidence tied the retained primary dictionary to the BIN/ELF and matched active metadata, with no direct flashed-image readback.

| Controller | Fixture choice | Scope |
| --- | --- | --- |
| Primary (STM32G0B1) | Phase 3A retained dictionary | XY, initial connection and custom BDsensor schemas. |
| CB1 (Linux) | Existing pinned legacy Linux CI file-output dictionary | Generic Linux MCU and common message parser checks. Actual CB1 constants and Linux pin mappings remain unverified. |
| EBB36 (STM32G0B1) | Retained primary dictionary as a schema surrogate for shared stepper, UART and SPI operations | Same MCU family only. Do not bind it as an authenticated EBB36 dictionary or infer build constants, pin assignments or device behavior. |
| HBB (RP2040) | Existing Linux CI dictionary as a schema surrogate for button and NeoPixel commands | Generic command signatures only. Do not use it to create an RP2040 file-output connection or validate pins/timing. Use a legacy RP2040 build dictionary for a future board-family simulation and an attributable deployed dictionary for exact compatibility. |

No auxiliary dictionary is necessary for pre-identify configuration loading. Full four-controller file-output configuration encoding still needs suitable board dictionaries and independent attribution. Avoid substituting primary data under the three auxiliary names. The staged config probe below does not start a reactor or construct an MCU transport. Fixture checks do not replace the required observation of all four actual controllers on a later approved stationary startup.

## ShakeTune review

- The constructor has a default under the original printer data tree. The staged explicit `result_folder` supersedes that option default. A separate `RESULTS_BASE_FOLDER` still refers to the original config area if a caller reaches that fallback. The excerpt establishes the definition but does not establish all callers or reachability. The report below inventories those callsites from the exact staged package. Any constructor or ready path that falls back to original storage blocks startup.
- The fixed `/tmp/shaketune-{name}.csv` path is used by the accelerometer workflow. Graph code removes CSV files, so the original and candidate could collide via shared temporary names during a measurement. The configuration probe uses a private scratch `/tmp`. For the stationary startup leave ShakeTune measurements and graph generation uninvoked. Resolve temp isolation and every result fallback before admitting any ShakeTune commands. Static validation alone cannot demonstrate runtime cleanup or path isolation.
- Exact staged identity consists of the ShakeTune Python tree digest plus the reviewed source/log-path delta. Record Git HEAD and describe from the original linked source when its own Git metadata exists. A copied package can lack that metadata. A missing version label or an unrelated enclosing checkout is insufficient to identify an upstream release. The report labels provenance and prints the digest of the staged Python files by relative name and content. BDsensor's exact file hash is checked against the previously reconciled archive.

## One owner block on JZ-Main

Paste the entire block into PowerShell on JZ-Main. Enter the existing SSH destination if it differs from `biqu@Artsy`. It uses the existing verified SSH host key and authentication, performs only the remaining checks, and writes one report on the Windows desktop. Upload that report directly. The probe requires an already available, working Bubblewrap sandbox on Artsy. If it is unavailable or kernel policy blocks the namespace, the report records the blocker. An equivalent isolated copy rehearsal would then be needed. No installation or unsandboxed retry is part of this phase.

```powershell
$Target = Read-Host 'Artsy SSH destination [biqu@Artsy]'
if ([string]::IsNullOrWhiteSpace($Target)) { $Target = 'biqu@Artsy' }
if ($Target -notmatch '^[A-Za-z0-9_][A-Za-z0-9_.@-]*$') { throw 'Use an existing SSH alias or user@hostname' }
$Report = Join-Path ([Environment]::GetFolderPath('Desktop')) ('Artsy-Phase-3B2-Offline-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '.txt')
$Remote = @'
set -eu
C="$HOME/KVH-Preparation/Phase-3B2/candidate"
D="$HOME/KVH-Preparation/Phase-3A/Firmware/klipper.dict"
export LC_ALL=C
before=$(systemctl show klipper.service -p MainPID --value)
printf 'Original Klipper PID before: %s\n' "$before"
test "$before" = 1116
trap 'rc=$?; after=$(systemctl show klipper.service -p MainPID --value) || after=unknown; printf "Original Klipper PID after: %s\n" "$after"; if [ "$before" != "$after" ]; then exit 1; fi; exit "$rc"' EXIT
test -r "$C/klipper/klippy/chelper/c_helper.so"
test "$(git -C "$C/klipper" rev-parse HEAD)" = ae67559aa4f24dc2049fb4df97b55817b29e87cd
root=$(realpath -e "$HOME/klipper/klippy/extras/shaketune")
if top=$(git -C "$root" rev-parse --show-toplevel 2>/dev/null) &&
   [ "$(realpath -e "$top/shaketune" 2>/dev/null || true)" = "$root" ]; then
  printf 'Original ShakeTune HEAD: '
  git -C "$root" rev-parse HEAD
  printf 'Original ShakeTune describe: '
  git -C "$root" describe --tags --always --dirty
else
  printf '%s\n' 'Original ShakeTune Git provenance unavailable'
fi
"$C/venv/bin/python" -I -B - "$D" "$HOME/klipper/out/klipper.dict" <<'PY_DICT'
import hashlib
import json
from pathlib import Path
import sys
import zlib

digests = []
for name, path in zip(("retained primary", "original build output"), sys.argv[1:]):
    p = Path(path)
    if not p.is_file():
        print(f"{name}: unavailable")
        continue
    raw = p.read_bytes()
    data = json.loads(raw if raw.lstrip().startswith(b"{") else zlib.decompress(raw))
    digest = hashlib.sha256(raw).hexdigest()
    digests.append(digest)
    print(f"{name}: MCU={data['config'].get('MCU', 'unknown')} SHA256={digest}")
if len(digests) == 2:
    print("Dictionary files byte-identical:", digests[0] == digests[1])
PY_DICT
if ! command -v bwrap >/dev/null; then
  printf '%s\n' 'BLOCKED: Bubblewrap unavailable. No configuration loaded.'
  exit 2
fi
printf '%s\n' 'Starting isolated native configuration load'
timeout 90 env -i PATH=/usr/bin:/bin LANG=C bwrap --unshare-all --die-with-parent \
  --new-session --cap-drop ALL --ro-bind /usr /usr --ro-bind /lib /lib \
  --ro-bind-try /lib64 /lib64 --ro-bind-try /etc/fonts /etc/fonts \
  --ro-bind-try /etc/ld.so.cache /etc/ld.so.cache --dev /dev --proc /proc --tmpfs /tmp \
  --ro-bind "$C" "$C" --tmpfs "$C/comms" --chdir /tmp \
  --setenv HOME "$HOME" --setenv XDG_CACHE_HOME /tmp/cache \
  --setenv MPLCONFIGDIR /tmp/matplotlib --setenv PATH /usr/bin:/bin \
  --setenv USER biqu --setenv LOGNAME biqu \
  "$C/venv/bin/python" -I -B - "$C" <<'PY_LOAD'
import hashlib
from pathlib import Path
import re
import sys
import traceback

candidate = Path(sys.argv[1])
klippy_dir = candidate / "klipper/klippy"
shake = candidate / "addons/shaketune"
sys.path.insert(0, str(klippy_dir))

def require(condition, message):
    if not condition:
        raise RuntimeError(message)

try:
    import chelper
    import klippy
    import reactor

    # Load only the already-built Klippy helper.
    check_build_code = chelper.check_build_code
    def require_existing_helper(sources, target):
        require(not check_build_code(sources, target), "Native helper missing or stale")
        return False
    chelper.check_build_code = require_existing_helper

    empty_input = open("/dev/null", "rb")
    probe = klippy.Printer(reactor.Reactor(), None, {
        "config_file": str(candidate / "config/printer.cfg"),
        "log_file": str(candidate / "logs/klippy.log"),
        "debuginput": "/dev/null",
        "gcode_fd": empty_input.fileno(),
        "debugoutput": "/tmp/offline-mcu-output",
        "software_version": "phase-3b2-offline-config",
        "start_reason": "startup",
    })
    probe._read_config()  # No reactor.run(), _connect(), or _mcu_identify().
    for name in ("mcu", "mcu CB1", "mcu EBB36", "mcu HBB"):
        require(probe.lookup_object(name).is_fileoutput(), "MCU lacks file-output flag")
    probe.lookup_object("BDsensor")
    probe.lookup_object("shaketune")
    cfg = probe.lookup_object("configfile").get_status(0)["settings"]
    require(Path(cfg["shaketune"]["result_folder"]).resolve() == candidate / "ShakeTune_results",
            "ShakeTune effective result folder mismatch")
    require(Path(probe.lookup_object("virtual_sdcard").sdcard_dirname).resolve() == candidate / "gcodes",
            "Virtual SD path mismatch")
    bd = Path(sys.modules["extras.BDsensor"].__file__).resolve()
    require(bd.is_relative_to(candidate), "BDsensor source outside candidate")
    digest = hashlib.sha256(bd.read_bytes()).hexdigest()
    require(digest == "6e5f53975d51f0c6d774fe641104932c522066a9e2c7a0bfc7faf2816e95033e",
            "BDsensor staged hash differs from reviewed source")
    module = Path(sys.modules["extras.shaketune"].__file__).resolve()
    require(module.is_relative_to(shake), "ShakeTune package outside candidate")
    from extras.shaketune.shaketune_config import KLIPPER_FOLDER, KLIPPER_LOG_FOLDER
    require(KLIPPER_FOLDER.resolve() == candidate / "klipper", "ShakeTune source path mismatch")
    require(KLIPPER_LOG_FOLDER.resolve() == candidate / "logs", "ShakeTune log path mismatch")
    print("PASS: Klippy configuration loaded with staged BDsensor and ShakeTune")

    tree = hashlib.sha256()
    for path in sorted(shake.rglob("*.py")):
        require(path.resolve().is_relative_to(shake), "External ShakeTune source link")
        name = path.relative_to(shake)
        content = path.read_bytes()
        tree.update(str(name).encode() + b"\0" + hashlib.sha256(content).digest())
        for line_num, line in enumerate(content.decode("utf-8").splitlines(), 1):
            for token in re.findall(r"RESULTS_BASE_FOLDER|result_folder|/tmp/shaketune|git[ _]?(?:describe|version)|__version__", line, re.I):
                print(f"ShakeTune {name}:{line_num} {token}")
    print("ShakeTune staged Python tree SHA256:", tree.hexdigest())
except Exception as error:
    # Keep raw config text, deployment identifiers and exception values out of the report.
    print("FAIL: Offline configuration or provenance check:", type(error).__name__)
    if isinstance(error, RuntimeError) and len(error.args) == 1 and error.args[0] in {
        "Native helper missing or stale", "MCU lacks file-output flag",
        "BDsensor source outside candidate", "BDsensor staged hash differs from reviewed source",
        "ShakeTune package outside candidate", "ShakeTune source path mismatch",
        "ShakeTune log path mismatch", "External ShakeTune source link",
        "ShakeTune effective result folder mismatch", "Virtual SD path mismatch",
    }:
        print(error.args[0])
    for frame in traceback.extract_tb(error.__traceback__):
        print(f"  {Path(frame.filename).name}:{frame.lineno} {frame.name}")
    sys.exit(1)
PY_LOAD
printf '%s\n' 'PASS: Phase 3B.2 hardware-free configuration checks'
'@
($Remote -replace "`r", '') | & ssh -o StrictHostKeyChecking=yes -- $Target 'tr -d ''\015'' | bash -s' 2>&1 | Out-File -Encoding utf8 -LiteralPath $Report
$Exit = $LASTEXITCODE
"SSH validation exit status: $Exit" | Add-Content -Encoding utf8 -LiteralPath $Report
Write-Host "Upload this report: $Report"
```

## Readiness and rollback

**Static staging and original-host rollback preparation pass. Exact candidate configuration loading remains open until the report above shows a pass with the original PID unchanged.** A Bubblewrap, configuration, add-on provenance or path-isolation failure stops the gate. If any fallback callsite is reachable during config or ready callbacks and resolves outside candidate storage, resolve that candidate-side defect before requesting startup approval.

A later stationary startup requires separate explicit approval, evidence that the original host has exited and cannot auto-start during the trial, an available emergency stop path, and the agreed single-host rollback. Normal Klippy startup can issue MCU configuration and driver register writes. Require expected controller identities, clean identify/configure and candidate readiness with no unexpected actuation or writes into original paths. Stop on any identity or readiness discrepancy, transport fault, unexpected register/current state, or original-path access. Then stop the candidate, confirm its controller handles are released, restore the original service alone, and verify its original invocation, Moonraker reconnection and ready state. Leave the snapshot untouched for contingency recovery. Physical motion is a separate gate.

## Verification performed in the workspace

The reviewed legacy Klippy loaded the synthetic CoreXY configuration with the reactor idle in pre-identify state. Its native message parser loaded the retained primary dictionary and existing legacy Linux fixture and resolved the representative primary, CB1, EBB36 and HBB command groups listed above. The primary protocol checker also passed all five role flags. These fixture tests reused existing compiled assets. The workspace's read-only user-namespace map prevented running Bubblewrap here, and the exact staged ShakeTune bytes were unavailable. The JZ-Main block's remote Bash and embedded Python syntax were checked locally. The end-to-end PowerShell/SSH run remains pending.
