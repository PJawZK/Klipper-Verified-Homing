"""Owner-authorized stationary Artsy trial. Run under the systemd supervisor only."""

import base64
import hashlib
import json
import math
import os
from pathlib import Path
import pwd
import socket
import subprocess
import sys
import time
import urllib.request

STATE = Path("/run/kvh-artsy-phase3c")
DROPIN = Path("/run/systemd/system/klipper.service.d/90-kvh-phase3c.conf")
FENCE = STATE / "fence"
ARMED = STATE / "rollback-armed"
ORIGINAL = "klipper.service"
CANDIDATE = "kvh-artsy-stationary-candidate.service"
SUPERVISOR = "kvh-artsy-stationary-trial.service"
HOME = Path("/home/biqu")
STAGED = HOME / "KVH-Preparation/Phase-3B2/candidate"
ORIG_SRC = HOME / "klipper"
ORIG_PY = HOME / "klippy-env/bin/python"
ORIG_CFG = HOME / "printer_data/config/printer.cfg"
ORIG_SOCK = HOME / "printer_data/comms/klippy.sock"
NEW_SRC = STAGED / "klipper"
NEW_PY = STAGED / "venv/bin/python"
NEW_CFG = STAGED / "config/printer.cfg"
NEW_SOCK = STAGED / "comms/klippy.sock"
NEW_PTY = STAGED / "comms/klippy.serial"
MCUS = ("mcu", "mcu CB1", "mcu EBB36", "mcu HBB")
DRIVERS = ("tmc2209 stepper_x", "tmc2209 stepper_y")
HEATERS = ("extruder", "heater_bed")
BUTTONS = tuple(f"gcode_button key{number}" for number in range(1, 8))
BASE_CURRENT = 1.3054279037290106
REVISION = "ae67559aa4f24dc2049fb4df97b55817b29e87cd"
INPUTS = "904dcb4b9c20e1b3e4d743580d2801b3a5aa002bea0877b772636d7e40f9cb07"


class TrialError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise TrialError(message)


def command(*args, deadline=12, as_user=False):
    if as_user:
        args = ("/usr/sbin/runuser", "-u", "biqu", "--", *args)
    try:
        # Keep raw config, logs and process invocations out of the report.
        return subprocess.check_output(args, stderr=subprocess.DEVNULL,
                                       timeout=deadline, text=True).strip()
    except (OSError, subprocess.SubprocessError) as error:
        raise TrialError(f"{Path(args[0]).name} failed: {type(error).__name__}") from error


def systemctl(*args, deadline=12):
    return command("/usr/bin/systemctl", *args, deadline=deadline)


def property_of(unit, name):
    return systemctl("show", "-p", name, "--value", unit)


def klippy_processes():
    matches = set()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdecimal():
            continue
        try:
            args = (entry / "cmdline").read_bytes().split(b"\0")
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
        if any(arg.rsplit(b"/", 1)[-1] == b"klippy.py" for arg in args[1:]):
            matches.add(int(entry.name))
    return matches


def queued(unit):
    return any(unit in row.split() for row in
               systemctl("list-jobs", "--no-legend", "--plain", "--no-pager").splitlines())


def stopped(unit):
    return (property_of(unit, "ActiveState") in {"inactive", "failed"}
            and property_of(unit, "MainPID") == "0" and not queued(unit))


def rpc(path, method, params=None):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(1.5)
        connection.connect(str(path))
        connection.sendall(json.dumps({"id": 1, "method": method,
                                       "params": params or {}}).encode() + b"\x03")
        buf = bytearray()
        while b"\x03" not in buf:
            chunk = connection.recv(65536)
            require(chunk and len(buf) + len(chunk) < 2_000_000, "Invalid Klippy reply")
            buf.extend(chunk)
    reply = json.loads(buf.partition(b"\x03")[0])
    require(reply.get("id") == 1 and "result" in reply, "Klippy query failed")
    return reply["result"]


def ready(unit, src, python, config, api, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        pid = int(property_of(unit, "MainPID"))
        if pid:
            try:
                info = rpc(api, "info")
            except (FileNotFoundError, ConnectionError, TimeoutError):
                time.sleep(0.5)
                continue
            require(info["process_id"] == pid
                    and info["klipper_path"] == str(src)
                    and info["python_path"] == str(python)
                    and info["config_file"] == str(config), "Unexpected Klippy identity")
            require(info["state"] in {"startup", "ready"}, "Klippy entered an error state")
            if info["state"] == "ready":
                require(klippy_processes() == {pid}, "Klippy process exclusivity failed")
                return pid
        elif property_of(unit, "ActiveState") in {"failed", "inactive"}:
            break
        time.sleep(0.5)
    raise TrialError("Klippy did not reach ready within its budget")


def snapshot(api, candidate=False):
    keys = {name: ["mcu_version", "mcu_build_versions", "mcu_constants", "last_stats"]
            for name in MCUS}
    keys.update({name: ["run_current", "hold_current"] for name in DRIVERS})
    keys.update({name: ["target"] for name in HEATERS})
    keys.update({name: ["state"] for name in BUTTONS})
    keys.update({"print_stats": ["state"], "idle_timeout": ["state"],
                 "virtual_sdcard": ["is_active"], "toolhead": ["homed_axes"]})
    if candidate:
        keys["configfile"] = ["settings"]
    status = rpc(api, "objects/query", {"objects": keys})["status"]
    require(all(status[name]["target"] == 0 for name in HEATERS), "Heater target is nonzero")
    require(all(status[name]["state"] == "RELEASED" for name in BUTTONS),
            "At least one controller button is not released")
    require(status["print_stats"]["state"] in {"standby", "complete", "cancelled", "error"}
            and status["idle_timeout"]["state"] in {"Ready", "Idle"}
            and status["virtual_sdcard"]["is_active"] is False, "Printer is not idle")
    if candidate:
        require(status["toolhead"]["homed_axes"] == "", "Unexpected homed coordinates")
        settings = status["configfile"]["settings"]
        require({"bdsensor", "shaketune"} <= {key.lower() for key in settings},
                "Required candidate add-ons are missing")
    result = {"identity": {}, "comms": {}, "current": {}}
    for name in MCUS:
        item = status[name]
        stats = item["last_stats"]
        require(item["mcu_version"] and item["mcu_constants"].get("MCU"),
                "Controller identity is missing")
        result["identity"][name] = [item["mcu_version"], item["mcu_build_versions"],
                                    item["mcu_constants"]]
        values = {key: stats[key] for key in ("bytes_invalid", "bytes_retransmit",
                  "ready_bytes", "upcoming_bytes", "send_seq", "receive_seq")}
        require(all(type(value) is int and value >= 0 for value in values.values()),
                "Controller counters are unavailable")
        require(values["bytes_invalid"] == 0, "Invalid controller communication bytes")
        result["comms"][name] = values
    for name in DRIVERS:
        result["current"][name] = [status[name]["run_current"], status[name]["hold_current"]]
        require(all(math.isclose(current, BASE_CURRENT, rel_tol=0, abs_tol=0.001)
                    for current in result["current"][name]), "Unexpected XY runtime current")
    return result


def compare(first, second, *, same_connection, currents=True):
    require(first["identity"] == second["identity"], "MCU identity changed")
    for name in MCUS:
        before, after = first["comms"][name], second["comms"][name]
        if same_connection:
            require(after["bytes_retransmit"] == before["bytes_retransmit"]
                    and after["send_seq"] >= before["send_seq"]
                    and after["receive_seq"] >= before["receive_seq"],
                    "Communication counters changed unexpectedly")
            for key in ("ready_bytes", "upcoming_bytes"):
                require(not (before[key] and after[key]), "Persistent controller send backlog")
            require(not (before["send_seq"] != before["receive_seq"]
                         and after["send_seq"] != after["receive_seq"]),
                    "Persistent unacknowledged controller messages")
    if currents:
        for name in DRIVERS:
            require(all(math.isclose(left, right, rel_tol=0, abs_tol=0.001)
                        for left, right in zip(first["current"][name], second["current"][name])),
                    "XY runtime current changed")


def report_snapshot(label, data):
    print(label, json.dumps({"comms": data["comms"], "xy_run_hold_amps": data["current"]},
                            sort_keys=True), flush=True)


def check_moonraker(original_pid, seconds):
    end = time.monotonic() + seconds
    http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while time.monotonic() < end:
        try:
            with http.open("http://127.0.0.1:7125/server/info", timeout=1.5) as reply:
                server = json.load(reply)["result"]
            with http.open("http://127.0.0.1:7125/printer/info", timeout=1.5) as reply:
                printer = json.load(reply)["result"]
            if (server["klippy_connected"] and server["klippy_state"] == "ready"
                    and printer["process_id"] == original_pid
                    and printer["config_file"] == str(ORIG_CFG)):
                return
        except OSError:
            pass
        time.sleep(0.5)
    raise TrialError("Moonraker original-host reconnection was not confirmed")


def check_inputs():
    require(command("/usr/bin/git", "-C", str(NEW_SRC), "rev-parse", "HEAD",
                    as_user=True) == REVISION, "Candidate Klipper revision changed")
    require(not command("/usr/bin/git", "-C", str(NEW_SRC), "diff", "--binary", "HEAD",
                        as_user=True), "Candidate tracked source changed")
    config = STAGED / "config"
    shake = STAGED / "addons/shaketune"
    require((NEW_SRC / "klippy/extras/shaketune").resolve() == shake,
            "Candidate ShakeTune link changed")
    require(not any(path.is_symlink() for root in (config, shake)
                    for path in root.rglob("*") if path.is_dir()),
            "External or unreviewed staged directory link")
    paths = [path for path in config.rglob("*.cfg") if path.is_file()]
    paths += [path for path in shake.rglob("*")
              if path.suffix in {".py", ".png", ".cfg"} and path.is_file()]
    paths += [NEW_SRC / "klippy/extras/BDsensor.py"]
    digest = hashlib.sha256()
    for path in sorted(paths):
        require(path.resolve().is_relative_to(STAGED), "Staged file escaped candidate storage")
        digest.update(path.relative_to(STAGED).as_posix().encode() + b"\0"
                      + hashlib.sha256(path.read_bytes()).digest())
    require(len(paths) == 29 and digest.hexdigest() == INPUTS, "Reviewed staged inputs changed")
    require(not any(os.path.lexists(path) for path in (NEW_SOCK, NEW_PTY)),
            "Candidate API or PTY path already exists")
    require(not any((STAGED / "gcodes").iterdir()), "Candidate virtual SD is not empty")
    for path in (NEW_PY, NEW_CFG):
        command("/usr/bin/test", "-r", str(path), as_user=True)
    for folder in ("comms", "logs"):
        command("/usr/bin/test", "-w", str(STAGED / folder), as_user=True)


def fence_original():
    ARMED.touch(exist_ok=False)
    DROPIN.parent.mkdir(exist_ok=True)
    with DROPIN.open("x") as output:
        output.write(f"[Unit]\nConditionPathExists=!{FENCE}\n")
    systemctl("daemon-reload")
    require(str(DROPIN) in property_of(ORIGINAL, "DropInPaths").split()
            and f"ConditionPathExists=!{FENCE}" in systemctl("cat", ORIGINAL),
            "Original-service fence did not load")
    FENCE.touch(exist_ok=False)


def switch():
    require(not any(p.exists() for p in (DROPIN, FENCE, ARMED)), "An earlier trial fence exists")
    require(property_of(CANDIDATE, "LoadState") == "not-found" and not queued(CANDIDATE),
            "Candidate unit already exists")
    require(not property_of(ORIGINAL, "DropInPaths"), "Original service drop-ins changed")
    check_inputs()
    original_pid = ready(ORIGINAL, ORIG_SRC, ORIG_PY, ORIG_CFG, ORIG_SOCK, 8)
    check_moonraker(original_pid, 5)
    baseline = snapshot(ORIG_SOCK)
    time.sleep(2)
    original = snapshot(ORIG_SOCK)
    compare(baseline, original, same_connection=True)
    report_snapshot("Original baseline:", original)
    (STATE / "baseline").write_text(json.dumps(original))
    fence_original()
    systemctl("stop", ORIGINAL, deadline=35)
    require(FENCE.exists() and stopped(ORIGINAL) and not klippy_processes(),
            "Original Klippy teardown could not be established")
    print("Original fenced and stopped. Starting one bounded stationary candidate.", flush=True)
    command("/usr/bin/systemd-run", "--quiet", f"--unit={CANDIDATE}",
            "--property=Type=exec", "--property=Restart=no", "--property=RuntimeMaxSec=55s",
            "--property=TimeoutStopSec=8s", "--property=KillMode=control-group",
            "--property=UMask=0077", "--property=User=biqu",
            f"--property=WorkingDirectory={NEW_SRC}", f"--setenv=HOME={HOME}",
            str(NEW_PY), str(NEW_SRC / "klippy/klippy.py"), str(NEW_CFG),
            "-I", str(NEW_PTY), "-l", str(STAGED / "logs/klippy.log"), "-a", str(NEW_SOCK))
    pid = ready(CANDIDATE, NEW_SRC, NEW_PY, NEW_CFG, NEW_SOCK, 24)
    first = snapshot(NEW_SOCK, True)
    compare(original, first, same_connection=False)
    time.sleep(4)
    require(ready(CANDIDATE, NEW_SRC, NEW_PY, NEW_CFG, NEW_SOCK, 3) == pid
            and FENCE.exists() and stopped(ORIGINAL), "Stationary process isolation changed")
    second = snapshot(NEW_SOCK, True)
    compare(first, second, same_connection=True)
    report_snapshot("Candidate first sample:", first)
    report_snapshot("Candidate second sample:", second)
    print("PASS: stationary host checks. Owner physical observation still required.", flush=True)
    (STATE / "measurement-pass").touch()


def rollback():
    if not ARMED.exists():
        print("Rollback: preflight ended before service changes.", flush=True)
        return
    if property_of(CANDIDATE, "LoadState") != "not-found" or queued(CANDIDATE):
        systemctl("stop", CANDIDATE, deadline=16)
    require(stopped(CANDIDATE), "Candidate stop unconfirmed; original remains fenced")
    original_pid = int(property_of(ORIGINAL, "MainPID"))
    allowed = {original_pid} if original_pid else set()
    require(klippy_processes() == allowed and not queued(ORIGINAL),
            "Unconfirmed Klippy teardown; original remains fenced")
    # Keep the sentinel in place until the loaded drop-in has been removed.
    DROPIN.unlink(missing_ok=True)
    systemctl("daemon-reload")
    require(str(DROPIN) not in property_of(ORIGINAL, "DropInPaths").split(),
            "Runtime fence removal unconfirmed")
    FENCE.unlink(missing_ok=True)
    if not original_pid:
        systemctl("start", ORIGINAL, deadline=20)
    restored = ready(ORIGINAL, ORIG_SRC, ORIG_PY, ORIG_CFG, ORIG_SOCK, 30)
    baseline = json.loads((STATE / "baseline").read_text())
    actual = snapshot(ORIG_SOCK)
    compare(baseline, actual, same_connection=False)
    check_moonraker(restored, 20)
    report_snapshot("Restored original:", actual)
    print("PASS: original Klippy ready alone and Moonraker reconnected.", flush=True)


def submit(payload):
    STATE.mkdir(mode=0o750)  # Existence blocks duplicate submissions.
    account = pwd.getpwnam("biqu")
    os.chown(STATE, 0, account.pw_gid)
    STATE.chmod(0o750)
    worker = STATE / "worker.py"
    worker.write_bytes(base64.b64decode(payload, validate=True))
    worker.chmod(0o600)
    log = STATE / "report"
    log.touch(mode=0o640)
    os.chown(log, 0, account.pw_gid)
    python = "/usr/bin/python3"
    command("/usr/bin/systemd-run", "--quiet", "--no-block", f"--unit={SUPERVISOR}",
            "--property=Type=exec", "--property=RuntimeMaxSec=110s",
            "--property=TimeoutStopSec=120s", "--property=KillMode=control-group",
            f"--property=StandardOutput=append:{log}", f"--property=StandardError=append:{log}",
            f"--property=ExecStopPost={python} -I -B {worker} rollback",
            python, "-I", "-B", str(worker), "switch")


def main():
    mode = sys.argv[1]
    require(os.geteuid() == 0, "The supervisor requires root")
    if mode == "submit":
        submit(sys.argv[2])
    elif mode == "switch":
        switch()
    elif mode == "rollback":
        # ExecStopPost is managed by PID 1 and runs after the worker cgroup stops.
        try:
            rollback()
        except Exception as error:
            print("ROLLBACK UNCONFIRMED:", safe_error(error), flush=True)
            result = "rollback-unconfirmed"
        else:
            success = os.environ.get("SERVICE_RESULT") == "success"
            result = "pass" if success and (STATE / "measurement-pass").exists() else "trial-failed"
        done = STATE / "result.tmp"
        done.write_text(result + "\n")
        done.chmod(0o644)
        print("FINAL:", result, flush=True)
        done.rename(STATE / "result")
        sys.exit(0 if result == "pass" else 1)
    else:
        raise TrialError("Unsupported mode")


def safe_error(error):
    return str(error) if isinstance(error, TrialError) else type(error).__name__


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("STOP:", safe_error(error), flush=True)
        sys.exit(1)
