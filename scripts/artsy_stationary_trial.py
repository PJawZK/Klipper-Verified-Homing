"""Owner-authorized stationary Artsy trial. Run under the systemd supervisor only."""

import base64
import errno
from configparser import RawConfigParser
import fcntl
import glob
import hashlib
import json
import math
import os
from pathlib import Path
import pwd
import re
import select
import socket
import stat
import subprocess
import sys
import time
import tempfile
import urllib.request

STATE = Path("/run/kvh-artsy-phase3c")
DROPIN = Path("/run/systemd/system/klipper.service.d/90-kvh-phase3c.conf")
FENCE = STATE / "fence"
ARMED = STATE / "rollback-armed"
ORIGINAL = "klipper.service"
CANDIDATE = "kvh-artsy-stationary-candidate.service"
SUPERVISOR = "kvh-artsy-stationary-trial.service"
NATIVE_MASK = Path("/etc/systemd/system") / SUPERVISOR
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
# Exact patched files from patches/artsy-phase4a-legacy.patch.
PHASE4A_CORE = {
    "klippy/toolhead.py": "367da6a8111198a2922a47913cb25e8cad20fdc05cefaedcd8a5002f49f07639",
    "klippy/extras/homing.py": "d728dfbc31a0a58075be68b43e8c3987e298b555f3cb2b4e919e2c76e6a0d50c",
    "klippy/extras/gcode_button.py": "aa38aa8909b1cfee273580e9701fb362623d923739a770f5a43886a0403d5fc5",
    "klippy/extras/tmc.py": "a176a70a04858734bd2d573aa26d65a60104a5dd85ada9c7b438bd895236f90e",
    "klippy/extras/tmc_uart.py": "c7d10d1fae27712a66c96110fad9da200ada44db2b0590b9c26b2234964534f1",
}
# Populated by the independently reviewed owner launcher, never by stationary mode.
PHASE4A_PAYLOAD = None
LIVE_Y_ACCEPTANCE = False
LIVE_X_PROPOSAL = None
# Accepted Phase 3B.2 export manifest. Fingerprints only.
INPUTS = {
    'addons/shaketune/__init__.py':
        '2b0eef11cc0d4e8ca31bc83790aea55ffc6f0be75f3015d01c4c91757919f2f2',
    'addons/shaketune/commands/__init__.py':
        '9900116ed853b99746b82f26fd27456007f87ab9d544378eda2943084a4be1c7',
    'addons/shaketune/commands/accelerometer.py':
        'b64374e4c53152b09657a715313feca809f92c44fbb4a587debce71e91221f4d',
    'addons/shaketune/commands/axes_map_calibration.py':
        'eaf18daea9734f1577a01da732206175e52049d69257601a7157a786209cd1ea',
    'addons/shaketune/commands/axes_shaper_calibration.py':
        'c786024f01a9ab49abd9603764ee9166b76535d3f345bfccd43f1747c5e28286',
    'addons/shaketune/commands/compare_belts_responses.py':
        '68424943001101ded2f3e6be1248dfd6939135a50078f23983c18d6121ad0b2f',
    'addons/shaketune/commands/create_vibrations_profile.py':
        '6ac8950967bb30e6de30649b83743b7c8ffb65113517a3e36b6870f57d18328c',
    'addons/shaketune/commands/excitate_axis_at_freq.py':
        '64cc16030f966ff59fc7852b3b8f3232d4c7d1d0bbd7a4c55fc5a9f62efe5901',
    'addons/shaketune/dummy_macros.cfg':
        '0062b631469367642efa57c72355019f54ea613759d5f99add51af3bc659c74f',
    'addons/shaketune/graph_creators/__init__.py':
        '3729d4c32045f0572b82e6a51a0b5100a837db04ec0373241b3f12e820c9f873',
    'addons/shaketune/graph_creators/axes_map_graph_creator.py':
        'dc5a298a9f23bc35a479a17f14584fa974d34be84625e9be46934447ec920541',
    'addons/shaketune/graph_creators/belts_graph_creator.py':
        '59f0c20535542cc1997ffc86ddac473c615a77c3b6dc930d007dacc30219fba5',
    'addons/shaketune/graph_creators/graph_creator.py':
        '75b2b66ee788fc2eb71097a9c629e02af333989d5951448511962e3310b152fc',
    'addons/shaketune/graph_creators/klippain.png':
        '62926dea6d047308c35def3f9beef3836e60bf697d52998bee61ac83285c4e9e',
    'addons/shaketune/graph_creators/shaper_graph_creator.py':
        '150ccc1f1e8bb374c46620c225fe9d02d2b79e7f274c419fddae453a5907f334',
    'addons/shaketune/graph_creators/static_graph_creator.py':
        'aa3b1d8e89049b8c9341cdf4872a912b3ffad0af5e74cc15fe52e0a7e45374d2',
    'addons/shaketune/graph_creators/vibrations_graph_creator.py':
        '01e6963efea3cb825f40a83c15abab77dbd73e34d10092f641dfdcdfceeec613',
    'addons/shaketune/helpers/__init__.py':
        '01278e9cd7109c010e02f953a8dfac6c76bb3f9b91f1a0e3cb0dd01571fe6da7',
    'addons/shaketune/helpers/common_func.py':
        'd304b7ea0bb26483d54a774ac955746720ab4edac008cbc04c134dd4774c5da7',
    'addons/shaketune/helpers/console_output.py':
        '0ed9bb3fbee6861d2d972f126c10987d63103059bf0915ed952a0edf5b1540f9',
    'addons/shaketune/helpers/motors_config_parser.py':
        'a3071a14096788826caf53b2f08d3430cd5737fb6a276a33cd7b3a9baa0ab22b',
    'addons/shaketune/helpers/resonance_test.py':
        'd29fde0ff9d708d60ee119265fb2021b3875e0cf2aeabeda18752b5fdfaa00fe',
    'addons/shaketune/shaketune.py':
        'e9570d523485c0944cdb2f089b442b966e6885462f7eb7fab0ecc276fa1c088d',
    'addons/shaketune/shaketune_config.py':
        'ae796992af656ddcae65eab3018702291d08a9a2954b12a24c11dec1bee0b803',
    'addons/shaketune/shaketune_process.py':
        '6649ed67cc0617f1a6a2ef3a3aec202fe864c1e333559e6eabc6afd13e3fdbc7',
    'config/Macros/macros_artsy.cfg':
        '39c99bcfa897ff518e370663fc3ad530eb291120d06b42278e1abfc202ef6d7a',
    'config/Macros/mainsail.cfg':
        'af6ab6b10e1e6d8c5ff4bdea84754a07682b309bc88829b58d8156c2e558db65',
    'config/printer.cfg':
        'f5fbfd5c194608a5ef7388783a6c55adb14f6843dec0371494da78277e933db8',
    'klipper/klippy/extras/BDsensor.py':
        '6e5f53975d51f0c6d774fe641104932c522066a9e2c7a0bfc7faf2816e95033e',
}


class TrialError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise TrialError(message)


def command(*args, deadline=12, as_user=False):
    operation = Path(args[0]).name
    if operation == "git" and len(args) > 3 and args[1] == "-C":
        operation = "git " + args[3]
    if as_user:
        operation += " as biqu"
        args = ("/usr/sbin/runuser", "-u", "biqu", "--", *args)
    try:
        # Keep raw config, logs and process invocations out of the report.
        return subprocess.check_output(args, stderr=subprocess.DEVNULL,
                                       timeout=deadline, text=True).strip()
    except subprocess.TimeoutExpired as error:
        raise TrialError(f"{operation} timed out after {deadline}s") from error
    except (OSError, subprocess.SubprocessError) as error:
        raise TrialError(f"{operation} failed: {type(error).__name__}") from error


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


class RPCPending(TrialError):
    pass


def rpc_host(path):
    return "original" if path == ORIG_SOCK else "candidate"


def rpc(path, method, params=None, *, timeout=1.5):
    return rpc_once(path, method, params, timeout=timeout)


def rpc_once(path, method, params=None, *, timeout=1.5):
    began = time.monotonic()
    deadline = began + timeout
    operation = "socket"

    def context(number):
        label = "none" if number is None else f"{number}/{errno.errorcode.get(number, 'UNKNOWN')}"
        return (f"{rpc_host(path)} Klippy {method} {operation} errno={label} "
                f"rpc_elapsed={time.monotonic() - began:.2f}s")

    try:
        with socket.socket(socket.AF_UNIX) as connection:
            def remaining(next_operation):
                nonlocal operation
                operation = next_operation
                budget = deadline - time.monotonic()
                if budget <= 0:
                    raise socket.timeout("Klippy request deadline expired")
                connection.settimeout(budget)

            remaining("connect")
            connection.connect(str(path))
            remaining("send")
            connection.sendall(json.dumps({"id": 1, "method": method,
                                           "params": params or {}}).encode() + b"\x03")
            buf = bytearray()
            while b"\x03" not in buf:
                remaining("receive")
                chunk = connection.recv(65536)
                if not chunk:
                    raise RPCPending(f"{context(None)} peer closed before reply")
                require(len(buf) + len(chunk) < 2_000_000, "Oversized Klippy reply")
                buf.extend(chunk)
    except OSError as error:
        transient = {
            "connect": {errno.ENOENT, errno.ECONNREFUSED, errno.EAGAIN,
                        errno.EINTR, errno.EINPROGRESS, errno.EALREADY, errno.ECONNRESET,
                        errno.ETIMEDOUT},
            "send": {errno.EAGAIN, errno.EINTR, errno.EPIPE, errno.ECONNRESET, errno.ETIMEDOUT},
            "receive": {errno.EAGAIN, errno.EINTR, errno.ECONNRESET, errno.ETIMEDOUT},
        }
        pending = isinstance(error, socket.timeout) or error.errno in transient.get(operation, set())
        error_type = RPCPending if pending else TrialError
        raise error_type(f"{context(error.errno)} {type(error).__name__}") from error
    operation = "decode"
    try:
        reply = json.loads(buf.partition(b"\x03")[0])
    except (ValueError, UnicodeError) as error:
        raise TrialError(f"{context(None)} malformed Klippy reply") from error
    require(isinstance(reply, dict) and reply.get("id") == 1 and "result" in reply,
            f"{context(None)} Klippy query failed")
    return reply["result"]


def read_startup_tail(path):
    # Read from the Klippy account, including when the supervisor runs as root.
    reader = r"""
import sys
with open(sys.argv[1], "rb") as stream:
    length = stream.seek(0, 2)
    stream.seek(max(0, length - 262144))
    print(stream.read(262144).decode("utf-8", errors="replace"), end="")
"""
    try:
        if os.geteuid() == 0:
            return command("/usr/bin/python3", "-I", "-B", "-c", reader, str(path),
                           as_user=True, deadline=2)
        return command("/usr/bin/python3", "-I", "-B", "-c", reader, str(path), deadline=2)
    except TrialError:
        return ""


# Pinned legacy stack. Match only a complete pre-ready button rejection.
# Do not alter live callbacks (including M112) or general trial admission.
_HBB_STARTUP = f"""Script running error
Traceback (most recent call last):
  File "{NEW_SRC}/klippy/extras/gcode_button.py", line 46, in button_callback
    self.gcode.run_script(template.render())
  File "{NEW_SRC}/klippy/gcode.py", line 232, in run_script
    self._process_commands(script.split('\\n'), need_ack=False)
  File "{NEW_SRC}/klippy/gcode.py", line 214, in _process_commands
    handler(gcmd)
  File "{NEW_SRC}/klippy/gcode.py", line 288, in cmd_default
    raise gcmd.error(self.printer.get_state_message()[0])
gcode.CommandError:
Printer is not ready
The klippy host software is attempting to connect.  Please
retry in a few moments.""".splitlines()


def startup_progress(text, since=None, *, native_update=False):
    if since is not None:
        starts = list(re.finditer(r"^Start printer at .* \((\d+\.\d+) [\d.]+\)$", text, re.M))
        if not starts or float(starts[-1][1]) < since - 0.1:
            return "waiting for current Klippy log", False, None
        text = text[starts[-1].start():]
    loaded, configured = set(), set()
    milestone = "waiting for Klippy log"
    in_config = False
    required = {"mcu", "CB1", "EBB36", "HBB"}
    lines = text.splitlines()
    callbacks = 0
    for index, line in enumerate(lines):
        if line.startswith("===== Config file ====="):
            milestone = "reading configuration"
            in_config = True
        elif in_config and line == "=======================":
            in_config = False
            milestone = "configuration dumped; loading modules"
        elif not in_config:
            if (native_update and required <= configured and callbacks < len(BUTTONS)
                    and index and line == _HBB_STARTUP[1]
                    and [part.rstrip() for part in lines[index - 1:index - 1 + len(_HBB_STARTUP)]]
                    == _HBB_STARTUP):
                callbacks += 1
                continue
            if line.startswith(("Config error", "Protocol error", "MCU error during connect",
                                "Unhandled exception during", "Transition to shutdown state:",
                                "Traceback (most recent call last):")):
                # Keep the fatal gate. Include the exception, without copying
                # stack frames, source statements or the rest of the log.
                for detail in lines[index + 1:index + 65]:
                    if not detail.strip() or detail.startswith((" ", "Traceback (")):
                        continue
                    if re.match(r"^[A-Za-z_][.\w]*:", detail):
                        line += " " + detail[:300]
                    break
                return milestone, False, line
            if line.startswith(("Starting Klippy", "Start printer at")):
                milestone = "Klippy process starting"
            if line.startswith("mcu ") and "Starting " in line and " connect" in line:
                milestone = "connecting to MCUs"
            match = re.match(r"^(Loaded|Configured) MCU '([^']+)'", line)
            if match:
                (loaded if match[1] == "Loaded" else configured).add(match[2])
                milestone = f"MCUs identified={len(loaded)}/4 configured={len(configured)}/4"
    if callbacks:
        print(f"Native update: {callbacks} pre-ready HBB callback rejections; checking API", flush=True)
    return milestone, required <= configured, None


def ready(unit, src, python, config, api, seconds, *, log=None, since=None, began=None,
          native_update=False):
    began = time.monotonic() if began is None else began
    end = began + seconds
    last = "no process reported"
    milestone = "API readiness"
    while time.monotonic() < end:
        pid = int(property_of(unit, "MainPID"))
        state = property_of(unit, "ActiveState") if not pid else "running"
        if log is not None:
            current, poll_api, error = startup_progress(read_startup_tail(log), since, native_update=native_update)
            elapsed = time.monotonic() - began
            if current != milestone:
                print(f"{unit}: startup_elapsed={elapsed:.2f}s {current}", flush=True)
            milestone = current
            require(error is None, f"{unit}: startup_elapsed={elapsed:.2f}s {current}: {error}")
            if not poll_api:
                last = "waiting for MCU configuration before polling the API"
        else:
            poll_api = True
        if not pid and state in {"failed", "inactive"}:
            last = f"unit {state}"
            break
        budget = end - time.monotonic()
        if pid and poll_api and budget > 0:
            try:
                # A single longer in-flight startup probe limits queued
                # connections while Klippy is finishing its callbacks.
                info = (rpc(api, "info", timeout=min(4, budget)) if log is not None
                        else rpc(api, "info"))
            except TrialError as error:
                message = (f"{unit}: startup_elapsed={time.monotonic() - began:.2f}s "
                           f"{milestone}; {error}")
                if not isinstance(error, RPCPending):
                    raise TrialError(message) from error
                last = str(error)
                print(message, flush=True)
            else:
                require(info["process_id"] == pid
                        and info["klipper_path"] == str(src)
                        and info["python_path"] == str(python)
                        and info["config_file"] == str(config), "Unexpected Klippy identity")
                require(info["state"] in {"startup", "ready"},
                        f"{unit}: startup_elapsed={time.monotonic() - began:.2f}s "
                        f"{milestone}; Klippy state={info['state']}")
                last = "Klippy reported startup"
                if info["state"] == "ready":
                    require(klippy_processes() == {pid}, "Klippy process exclusivity failed")
                    return pid
        time.sleep(min(1.0, max(0, end - time.monotonic())))
    raise TrialError(f"{unit}: readiness ended at {time.monotonic() - began:.2f}s "
                     f"({milestone}; {last})")


BUTTON_ACTIONS = (
    "emergency stop", "firmware restart", "home Z", "home axes",
    "disable motors", "heat extruder", "heat bed",
)
COUNTERS = ("bytes_invalid", "bytes_retransmit", "ready_bytes", "upcoming_bytes",
            "send_seq", "receive_seq")


# Manufacturer HBB V1.0 is active-low. These exact Artsy inputs omit inversion
# and put actions on logical release, so a physically idle key reports PRESSED.
HBB_PROFILE = "039bc02c1fdc7057c386b755a9f86afc60684f72db6b332b0806acce2781c6f9"
HBB_COLOR_INDEPENDENT_PROFILE = "4ab5d6d3ac9a1281d31df6a031fd8d8bd07dd3445cf93abab52b056508f0d98c"

EBB36 = "mcu EBB36"
ORIG_LOG = HOME / "printer_data/logs/klippy.log"


def audited_hbb(config, *, allow_led_colors=False):
    if not isinstance(config, dict):
        return False
    sections = {key: value for key, value in config.items() if key.startswith("gcode_button ")}
    if set(sections) != set(BUTTONS) or not all(isinstance(value, dict) for value in sections.values()):
        return False
    profile = {}
    for key, options in sections.items():
        if not all(isinstance(value, str) for value in options.values()):
            return False
        profile[key] = {name: [line.strip() for line in value.splitlines() if line.strip()]
                        for name, value in options.items()}
    fingerprint = hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
    if fingerprint == HBB_PROFILE or not allow_led_colors:
        return fingerprint == HBB_PROFILE
    # Match the audited command, retaining LED name, index, line order,
    # and every other callback. Only native updates tolerate color edits.
    channel = r"(?:0(?:\.\d+)?|1(?:\.0+)?)"
    colors = re.compile(rf"^(SET_LED LED=HBB_LED )RED={channel} GREEN={channel} "
                        rf"BLUE={channel}( INDEX=[2-5])$")
    for options in profile.values():
        for name, lines in options.items():
            if name in ("press_gcode", "release_gcode"):
                options[name] = [colors.sub(r"\g<1>RGB\2", line) for line in lines]
    return (hashlib.sha256(json.dumps(profile, sort_keys=True).encode()).hexdigest()
            == HBB_COLOR_INDEPENDENT_PROFILE)


class TelemetryPending(TrialError):
    pass


def snapshot(api, candidate=False, historical_ebb=False, *, fresh_rollback=False, fresh_observer=False, historical_primary=False, after_adaptive_run=False, expected_currents=None):
    keys = {name: ["mcu_version", "mcu_build_versions", "mcu_constants", "last_stats"]
            for name in MCUS}
    keys.update({name: ["run_current", "hold_current"] for name in DRIVERS})
    keys.update({name: ["target"] for name in HEATERS})
    keys.update({name: ["state"] for name in BUTTONS})
    keys.update({"print_stats": ["state"], "idle_timeout": ["state"],
                 "virtual_sdcard": ["is_active"], "toolhead": ["homed_axes"]})
    keys["configfile"] = ["config", "settings"] if candidate or expected_currents else ["config"]
    status = rpc(api, "objects/query", {"objects": keys})["status"]
    issues, pending = [], []
    result = {"identity": {}, "comms": {}, "current": {}, "buttons": {}}

    def field(name, key):
        item = status.get(name)
        return item.get(key) if isinstance(item, dict) else None

    def known(value, choices):
        return value if isinstance(value, str) and value in choices else "UNAVAILABLE"

    for name in HEATERS:
        target = field(name, "target")
        if type(target) not in (int, float) or target != 0:
            issues.append(f"{name}: heater target is not confirmed zero")
    if not audited_hbb(field("configfile", "config"), allow_led_colors=expected_currents is not None):
        issues.append("Effective HBB pins or callback templates differ from the audited profile")
    result["buttons"] = {name: known(field(name, "state"), {"PRESSED", "RELEASED"})
                         for name in BUTTONS}
    new_host = ((fresh_rollback and api == ORIG_SOCK and not candidate)
                or (fresh_observer and candidate))
    hbb_pending = new_host and set(result["buttons"].values()) == {"RELEASED"}
    for name, action in zip(BUTTONS, BUTTON_ACTIONS):
        state = result["buttons"][name]
        if state != "PRESSED" and not hbb_pending:
            issues.append(f"{name}: expected idle-high PRESSED, got {state} (low action: {action})")
    print("Controller button states:", json.dumps(result["buttons"], sort_keys=True), flush=True)
    print("Audited HBB idle is logical PRESSED. Keep the keys untouched.", flush=True)
    print_state = field("print_stats", "state")
    idle_state = field("idle_timeout", "state")
    sd_active = field("virtual_sdcard", "is_active")
    idle_print_state = known(print_state, {"standby", "complete", "cancelled", "error"}) != "UNAVAILABLE"
    fresh_native = fresh_observer and candidate and api == ORIG_SOCK
    waiting_for_ready = (fresh_native or (fresh_rollback and api == ORIG_SOCK and not candidate)
                         or (after_adaptive_run and api != ORIG_SOCK and candidate))
    idle_pending = waiting_for_ready and idle_print_state and sd_active is False and idle_state == "Printing"
    if (not idle_print_state or sd_active is not False
            or (known(idle_state, {"Ready", "Idle"}) == "UNAVAILABLE" and not idle_pending)):
        issues.append(f"Printer idle state is not confirmed (print_stats={print_state!r}, "
                      f"idle_timeout={idle_state!r}, virtual_sd_active={sd_active!r})")
    if candidate:
        if field("toolhead", "homed_axes") != "":
            issues.append("Candidate unhomed state is not confirmed")
        settings = field("configfile", "settings")
        if not isinstance(settings, dict) or not {"bdsensor", "shaketune"} <= {
                key.lower() for key in settings}:
            issues.append("Required candidate add-ons are missing")
    for name in MCUS:
        version = field(name, "mcu_version")
        build = field(name, "mcu_build_versions")
        constants = field(name, "mcu_constants")
        if not version or build is None or not isinstance(constants, dict) or not constants.get("MCU"):
            issues.append(f"{name}: controller identity is missing")
        result["identity"][name] = [version, build, constants]
        stats = field(name, "last_stats")
        if stats is None or stats == {}:
            pending.append(name)
            continue
        values = {key: stats.get(key) for key in COUNTERS} if isinstance(stats, dict) else {}
        if len(values) != len(COUNTERS) or not all(type(v) is int and v >= 0 for v in values.values()):
            issues.append(f"{name}: controller counters are invalid or incomplete")
            continue
        historical = api == ORIG_SOCK and not candidate and not fresh_rollback and (
            (historical_ebb and name == EBB36) or (historical_primary and name == "mcu"))
        if values["bytes_invalid"] and not historical:
            issues.append(f"{name}: invalid communication bytes = {values['bytes_invalid']}")
        result["comms"][name] = values
    expected = (expected_currents(field("configfile", "settings")) if expected_currents
                else {name: (BASE_CURRENT, BASE_CURRENT) for name in DRIVERS})
    for name in DRIVERS:
        values = [field(name, "run_current"), field(name, "hold_current")]
        result["current"][name] = values
        if not all(type(value) in (int, float) and math.isclose(value, target, rel_tol=0, abs_tol=0.001)
                   for value, target in zip(values, expected[name])):
            issues.append(f"{name}: runtime current is outside the expected baseline or unavailable")
    if issues:
        for issue in issues:
            print("Stationary gate:", issue, flush=True)
        if pending:
            print("MCU statistics still pending:", ", ".join(pending), flush=True)
        raise TrialError("Stationary status checks failed")
    if hbb_pending:
        raise TelemetryPending("Fresh host HBB states still match the initialization default")
    if idle_pending:
        stage = ("Fresh native" if fresh_native else
                 "After adaptive run" if after_adaptive_run else "Fresh original")
        raise TelemetryPending(f"{stage}: no active print, waiting for idle_timeout to settle")
    if pending:
        raise TelemetryPending("MCU statistics still pending: " + ", ".join(pending))
    return result


def settled_snapshot(api, candidate=False, historical_ebb=False, *, fresh_rollback=False, fresh_observer=False, historical_primary=False, after_adaptive_run=False, expected_currents=None):
    # Klippy may report ready before the first periodic MCU stats callback.
    # Retry absent stats or a socket timeout; a reported unsafe status stops immediately.
    deadline = time.monotonic() + 4
    current_check = {"expected_currents": expected_currents} if expected_currents else {}
    while True:
        try:
            if after_adaptive_run:
                return snapshot(api, candidate, historical_ebb, after_adaptive_run=True, **current_check)
            if fresh_rollback or fresh_observer or historical_primary:
                return snapshot(api, candidate, historical_ebb, fresh_rollback=fresh_rollback,
                                fresh_observer=fresh_observer, historical_primary=historical_primary,
                                **current_check)
            return snapshot(api, candidate, historical_ebb, **current_check)
        except (TelemetryPending, RPCPending) as error:
            if time.monotonic() >= deadline:
                raise
            print(str(error), flush=True)
            time.sleep(0.5)


def compare(first, second, *, same_connection, defer_ready=False):
    issues = []
    ready_queues = set()
    for name in MCUS:
        if first["identity"][name] != second["identity"][name]:
            issues.append(f"{name}: MCU identity changed")
        before, after = first["comms"][name], second["comms"][name]
        if same_connection:
            if after["bytes_invalid"] != before["bytes_invalid"]:
                issues.append(f"{name}: invalid bytes changed from {before['bytes_invalid']} "
                              f"to {after['bytes_invalid']}")
            if (after["bytes_retransmit"] != before["bytes_retransmit"]
                    or after["send_seq"] < before["send_seq"]
                    or after["receive_seq"] < before["receive_seq"]):
                issues.append(f"{name}: communication counters changed unexpectedly")
            if before["upcoming_bytes"] and after["upcoming_bytes"]:
                issues.append(f"{name}: persistent upcoming_bytes send backlog")
            if before["ready_bytes"] and after["ready_bytes"]:
                ready_queues.add(name)
                if not defer_ready:
                    issues.append(f"{name}: persistent ready_bytes send backlog")
            if all(sample["send_seq"] != sample["receive_seq"] for sample in (before, after)):
                issues.append(f"{name}: persistent unacknowledged controller messages")
    for name in DRIVERS:
        if not all(math.isclose(left, right, rel_tol=0, abs_tol=0.001)
                   for left, right in zip(first["current"][name], second["current"][name])):
            issues.append(f"{name}: XY runtime current changed")
    if issues:
        for issue in issues:
            print("Stationary comparison:", issue, flush=True)
        raise TrialError("Stationary comparison failed: " + "; ".join(issues))

    return ready_queues


def verify_stationary_pair(first, second, api, *, candidate=False, historical_ebb=False,
                           historical_primary=False):
    pending = compare(first, second, same_connection=True, defer_ready=True)
    if not pending:
        return second
    print("Ready queue occupied in adjacent samples; checking for drain:", ", ".join(sorted(pending)),
          flush=True)
    anchor = second
    for delay in (0.6, 0.9, 1.3, 1.7):
        time.sleep(delay)
        previous = second
        options = {"historical_primary": True} if historical_primary else {}
        second = snapshot(api, candidate, historical_ebb, **options)
        report_snapshot("Queue drain sample:", second)
        pending.update(compare(previous, second, same_connection=True, defer_ready=True))
        require(all(second["comms"][name]["ready_bytes"]
                    <= max(anchor["comms"][name]["ready_bytes"], previous["comms"][name]["ready_bytes"])
                    for name in pending), "Ready queue grew during the drain check")
        if all(second["comms"][name]["ready_bytes"] == 0
               and second["comms"][name]["send_seq"] == second["comms"][name]["receive_seq"]
               and second["comms"][name]["receive_seq"] > anchor["comms"][name]["receive_seq"]
               for name in pending):
            print("PASS: ready queue drain observed with fresh acknowledged traffic.", flush=True)
            return second
    raise TrialError("Ready queue drain was not observed within the budget: " + ", ".join(sorted(pending)))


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


def check_manifest():
    config = STAGED / "config"
    shake = STAGED / "addons/shaketune"
    actual = {}
    issues = []

    def collect(path, boundary):
        name = path.relative_to(STAGED).as_posix()
        require(path.is_relative_to(boundary) and path.resolve().is_relative_to(boundary),
                f"Input outside staged subtree: {name}")
        if not path.is_file():
            issues.append(f"Required file missing or nonregular: {name}")
            return None
        data = path.read_bytes()
        actual[name] = hashlib.sha256(data).hexdigest()
        return data

    def includes(path, active):
        path = Path(os.path.abspath(path))
        require(path.is_relative_to(config), "Include outside staged config")
        require(path not in active, f"Recursive config include: {path.relative_to(STAGED)}")
        data = collect(path, config)
        if data is None:
            return
        for line in data.decode().split("\n"):
            section = RawConfigParser.SECTCRE.match(line.split("#", 1)[0])
            if not section or not section["header"].startswith("include "):
                continue
            pattern = os.path.abspath(path.parent / section["header"][8:].strip())
            require(Path(pattern).is_relative_to(config), "Include outside staged config")
            matches = sorted(glob.glob(pattern))
            if not matches and not glob.has_magic(pattern):
                issues.append(f"Missing include: {Path(pattern).relative_to(STAGED)}")
            for item in matches:
                includes(Path(item), active | {path})

    includes(NEW_CFG, set())
    require((NEW_SRC / "klippy/extras/shaketune").resolve() == shake,
            "Candidate ShakeTune link changed")
    for parent, directories, files in os.walk(shake):
        directories[:] = sorted(set(directories) - {"__pycache__", ".git"})
        require(not any((Path(parent) / name).is_symlink() for name in directories),
                "Unreviewed ShakeTune directory link")
        for name in sorted(files):
            path = Path(parent) / name
            if path.suffix != ".pyc":
                collect(path, shake)
    collect(NEW_SRC / "klippy/extras/BDsensor.py", NEW_SRC / "klippy/extras")

    for name in sorted(INPUTS.keys() | actual.keys()):
        expected, observed = INPUTS.get(name), actual.get(name)
        if expected != observed:
            kind = "Missing" if observed is None else "Unexpected" if expected is None else "Modified"
            issues.append(f"{kind}: {name!r} expected={expected or '<absent>'} "
                          f"actual={observed or '<absent>'}")
    if issues:
        for issue in issues:
            print("Manifest:", issue, flush=True)
        raise TrialError("Reviewed staged manifest differs")


def candidate_tracked_changes():
    # Compare working files directly with the pinned tree. Git diff can stall
    # while refreshing the index or running configured working-tree helpers.
    tree = command("/usr/bin/git", "-C", str(NEW_SRC), "ls-tree", "-r", "-z", REVISION,
                   as_user=True)
    require(tree.endswith("\0"), "Candidate pinned tree is empty or incomplete")
    end = time.monotonic() + 60
    changes = []
    root = NEW_SRC.resolve(strict=True)
    require(root == NEW_SRC, "Candidate source directory is redirected")
    checked_dirs = {root}
    for record in tree[:-1].split("\0"):
        require(time.monotonic() < end, "Candidate tracked-file verification exceeded 60s")
        metadata, name = record.split("\t", 1)
        mode, kind, expected = metadata.split()
        relative = Path(name)
        require(not relative.is_absolute() and ".." not in relative.parts
                and kind == "blob" and mode in {"100644", "100755"},
                "Unsupported candidate tracked tree entry")
        path = root / relative
        if path.parent not in checked_dirs:
            require(path.parent.resolve() == path.parent,
                    f"Candidate tracked directory is redirected: {relative.parent}")
            checked_dirs.add(path.parent)
        try:
            info = path.lstat()
        except FileNotFoundError:
            changes.append(name)
            continue
        if (not stat.S_ISREG(info.st_mode)
                or bool(info.st_mode & stat.S_IXUSR) != (mode == "100755")):
            changes.append(name)
            continue
        digest = hashlib.sha1(f"blob {info.st_size}\0".encode("ascii"))
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(256 * 1024), b""):
                require(time.monotonic() < end, "Candidate tracked-file verification exceeded 60s")
                digest.update(chunk)
        if digest.hexdigest() != expected:
            changes.append(name)
    return changes


def check_inputs():
    require(command("/usr/bin/git", "-C", str(NEW_SRC), "rev-parse", "HEAD",
                    as_user=True) == REVISION, "Candidate Klipper revision changed")
    changes = candidate_tracked_changes()
    require(not changes, f"Candidate tracked source changed: {', '.join(changes[:8])}")
    check_manifest()
    require(NEW_SOCK.parent.resolve() == NEW_SOCK.parent, "Candidate comms path is redirected")
    require(not any((STAGED / "gcodes").iterdir()), "Candidate virtual SD is not empty")
    for path in (NEW_PY, NEW_CFG):
        command("/usr/bin/test", "-r", str(path), as_user=True)
    for folder in ("comms", "logs"):
        command("/usr/bin/test", "-w", str(STAGED / folder), as_user=True)


def check_core_hashes():
    for name, expected in PHASE4A_CORE.items():
        path = NEW_SRC / name
        require(path.resolve() == path, f"Observer core source redirected: {name}")
        actual = command("/usr/bin/sha256sum", "--", str(path), as_user=True).split()[0]
        require(actual == expected, f"Observer core hash mismatch: {name}: {actual}")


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



def ebb_log_summary():
    # Recent log history may span sessions. Only live samples decide the gate.
    field = re.compile(r"(?:^|\s)EBB36:\s+([^:]*?)(?=\s+[\w-]+:\s|$)")
    count = re.compile(r"(?:^|\s)bytes_invalid=(\d+)(?:\s|$)")
    try:
        with ORIG_LOG.open("rb") as stream:
            stream.seek(max(0, ORIG_LOG.stat().st_size - 512 * 1024))
            lines = stream.read(512 * 1024).decode(errors="replace").splitlines()
    except OSError:
        print("EBB36 recent Klippy log: unavailable", flush=True)
        return
    samples = []
    for line in lines:
        if not line.startswith("Stats "):
            continue
        match = field.search(line)
        if match:
            value = count.search(match[1])
            if value:
                samples.append(int(value[1]))
    changes = [pair for pair in zip(samples, samples[1:]) if pair[0] != pair[1]]
    print("EBB36 recent log (may span sessions):",
          json.dumps({"samples": len(samples), "first": samples[0] if samples else None,
                      "last": samples[-1] if samples else None, "recent_changes": changes[-8:]}),
          flush=True)


def observe_original(original_pid):
    ebb_log_summary()
    first = settled_snapshot(ORIG_SOCK, False, True)
    report_snapshot("Original initial sample:", first)
    current = first
    for _ in range(2):
        time.sleep(5)
        previous, current = current, snapshot(ORIG_SOCK, False, True)
        report_snapshot("Original follow-up sample:", current)
        current = verify_stationary_pair(previous, current, ORIG_SOCK, historical_ebb=True)
        require(current["comms"][EBB36]["receive_seq"] > previous["comms"][EBB36]["receive_seq"],
                "EBB36 samples did not show fresh received traffic")
    require(ready(ORIGINAL, ORIG_SRC, ORIG_PY, ORIG_CFG, ORIG_SOCK, 3) == original_pid,
            "Original PID changed during stationary observation")
    print("PASS: EBB36 connected window showed zero new invalid bytes or retransmits.", flush=True)
    return current


def development_original_snapshot(original_pid):
    # A cumulative count alone cannot show whether the link is still corrupting
    # bytes. Qualify affected original-host counters on the same connection.
    first = settled_snapshot(ORIG_SOCK, historical_ebb=True, historical_primary=True)
    affected = {name for name in ("mcu", EBB36) if first["comms"][name]["bytes_invalid"]}
    if not affected:
        return first
    report_snapshot("Original cumulative counters:", first)
    current = first
    for _ in range(2):
        time.sleep(3)
        previous = current
        current = snapshot(ORIG_SOCK, historical_ebb=True, historical_primary=True)
        report_snapshot("Original qualification sample:", current)
        current = verify_stationary_pair(previous, current, ORIG_SOCK, historical_ebb=True,
                                         historical_primary=True)
        require(all(current["comms"][name]["receive_seq"] > previous["comms"][name]["receive_seq"]
                    for name in affected), "Original qualification did not show fresh received traffic")
    require(ready(ORIGINAL, ORIG_SRC, ORIG_PY, ORIG_CFG, ORIG_SOCK, 3) == original_pid,
            "Original PID changed during communication qualification")
    print("PASS: original-host window showed fresh traffic and no new invalid bytes or retransmits.",
          flush=True)
    return current



def candidate_log(stamp):
    return STAGED / "logs" / f"phase3c-{stamp}.log"


def failure_evidence():
    receipt = STATE / "candidate-start"
    if not receipt.is_file():
        return
    stamp = int(receipt.read_text())
    path = candidate_log(stamp)
    # Klippy user owns these logs. Read with that account, never through an
    # owner-writable path as root. Capture the beginning and end if needed.
    reader = r"""
import sys
with open(sys.argv[1], "rb") as stream:
    first = stream.read(96 * 1024)
    if stream.read(1):
        stream.seek(max(len(first), stream.seek(0, 2) - 32 * 1024))
        first += b"\n[Startup log clipped between head and tail]\n" + stream.read(32 * 1024)
print(first.decode("utf-8", errors="replace"), end="")
"""
    print("Candidate Klippy log for this attempt:", flush=True)
    try:
        log = command("/usr/bin/python3", "-I", "-B", "-c", reader, str(path),
                      as_user=True, deadline=3)
        print(log or "(empty log)", flush=True)
    except TrialError as error:
        print("Candidate startup log unavailable:", error, flush=True)
    print("Trial service journal:", flush=True)
    try:
        output = command("/usr/bin/journalctl", "--no-pager", "-o", "short-iso",
                         "--since", f"@{stamp // 1_000_000_000}", "-n", "80",
                         "-u", ORIGINAL, "-u", CANDIDATE, "-u", SUPERVISOR, deadline=3)
        print(output or "(no journal entries)", flush=True)
    except TrialError as error:
        print("Trial journal unavailable:", error, flush=True)


def phase4a_launcher():
    require(isinstance(PHASE4A_PAYLOAD, dict)
            and set(PHASE4A_PAYLOAD) == {"observer.py", "verified_homing.py", "legacy.patch"},
            "Reviewed Phase 4A payload unavailable")
    for name, data in PHASE4A_PAYLOAD.items():
        path = STATE / name
        with path.open("xb") as stream:
            stream.write(base64.b64decode(data, validate=True))
        path.chmod(0o644)
    patch = STATE / "legacy.patch"
    command("/usr/bin/git", "-C", str(NEW_SRC), "apply", "--check", str(patch), as_user=True)
    (STATE / "observer-patch-armed").touch(exist_ok=False)
    command("/usr/bin/git", "-C", str(NEW_SRC), "apply", str(patch), as_user=True)
    check_core_hashes()
    return STATE / "observer.py"


def restore_observer_source():
    receipt = STATE / "observer-patch-armed"
    if not receipt.exists():
        return
    tracked_diff = candidate_tracked_changes()
    if tracked_diff:
        check_core_hashes()
        command("/usr/bin/git", "-C", str(NEW_SRC), "apply", "--reverse",
                str(STATE / "legacy.patch"), as_user=True)
        require(not candidate_tracked_changes(), "Candidate source rollback differs from the reviewed base")
    receipt.unlink()


def protected_motion_rpc(api, method, params=None, *, timeout=18):
    receipt = STATE / "motion-pending"
    receipt.touch(exist_ok=False)
    try:
        # Never replay a mutating RPC after an ambiguous send or reply.
        if params is None:
            result = rpc_once(api, method, timeout=timeout)
        else:
            result = rpc_once(api, method, params, timeout=timeout)
    except TrialError:
        try:
            rpc_once(api, "emergency_stop", timeout=2)
        except TrialError as error:
            print("Emergency stop RPC unconfirmed:", error, flush=True)
        raise
    require(isinstance(result, dict), "Invalid motion RPC reply")
    return result


def endpoint_observation(api, budget=None, direction=1):
    require(direction in (-1, 1) and (direction == 1 or budget is not None),
            "Unsupported endpoint observation mode")
    params = None if budget is None else {"budget": budget}
    method = "kvh/observe_artsy_y" if direction > 0 else "kvh/observe_artsy_y_negative"
    result = protected_motion_rpc(api, method, params)
    print("Physical endpoint observation:", json.dumps(result, sort_keys=True), flush=True)
    require(result.get("safe_to_rollback") is True
            and result.get("reference_accepted") is False
            and (direction == 1 or result.get("direction") == -1),
            "Physical endpoint stop, direction or cleanup unconfirmed")
    (STATE / "motion-pending").unlink()
    if budget is not None:
        require(result.get("outcome") in {"trigger", "no_trigger"}
                and result.get("y_untrusted") is True and result.get("budget") == budget,
                "Physical endpoint observation failed")
        return result
    require(result.get("pass") is True, "Physical endpoint observation failed")
    (STATE / "measurement-pass").touch()
    return result


def pair_observation(api, first_budget, second_budget):
    # Two bounded native seek lifecycles plus release/settle; never replay.
    result = protected_motion_rpc(api, "kvh/observe_artsy_y_pair",
                                  {"first_budget": first_budget, "second_budget": second_budget},
                                  timeout=40)
    print("Physical combined Y observation:", json.dumps(result, sort_keys=True), flush=True)
    require(result.get("safe_to_rollback") is True
            and result.get("reference_accepted") is False
            and result.get("y_untrusted") is True
            and result.get("kind") == "bidirectional"
            and result.get("first_budget") == first_budget
            and result.get("second_budget") == second_budget,
            "Combined endpoint stop or cleanup unconfirmed")
    (STATE / "motion-pending").unlink()
    require(result.get("outcome") in {"pair_observed", "no_trigger"},
            "Combined endpoint observation failed")
    return result


def adaptive_store_path(axis="y"):
    # Keep persistent calibration outside the mutable staging tree.
    return Path("/var/lib/kvh-artsy") / f"adaptive-{axis}-reference.json"


def require_private_calibration_directory(directory):
    info = directory.lstat()
    require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.geteuid()
            and info.st_mode & 0o077 == 0, "Unsafe adaptive calibration directory")


def load_adaptive_policy(profile, path):
    from verified_homing import AdaptiveSpan
    policy = AdaptiveSpan(profile["low"], profile["high"],
                          profile["extension"], profile["tolerance"])
    try:
        require_private_calibration_directory(path.parent)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return policy
    except OSError as error:
        raise TrialError("Adaptive calibration file could not be opened safely") from error
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.geteuid()
                and info.st_mode & 0o077 == 0 and info.st_size <= 8192,
                "Unsafe adaptive calibration file")
        try:
            record = json.load(stream)
        except (ValueError, UnicodeError) as error:
            raise TrialError("Malformed adaptive calibration record") from error
    require(isinstance(record, dict) and record.get("version") == 2
            and type(record.get("learned")) in (int, float),
            "Unsupported adaptive calibration record")
    require(record.get("mechanical_profile") == profile["mechanical_profile"]
            and record.get("range") == [profile["low"], profile["high"]],
            "Calibration profile changed; inspect and archive old reference before recalibration")
    return AdaptiveSpan(policy.low, policy.high, policy.extension,
                        policy.tolerance, record["learned"])


def save_adaptive_policy(profile, policy, path, *, samples=()):
    require(policy.learned is not None, "No approved learned span")
    path.parent.mkdir(mode=0o700, exist_ok=True)
    require_private_calibration_directory(path.parent)
    # Atomic replacement, private mode, durable file and directory.
    fd, temporary = tempfile.mkstemp(prefix=".adaptive-", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump({"version": 2, "mechanical_profile": profile["mechanical_profile"],
                       "range": [policy.low, policy.high], "learned": policy.learned,
                       "operator_observed_spans": list(samples)}, stream,
                      allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def adaptive_observation(api, profile, policy, *, timeout=40):
    from observer import ENDPOINT_ADAPTIVE
    params = {"extension": profile["extension"], "tolerance": profile["tolerance"], "profile": profile}
    result = protected_motion_rpc(api, ENDPOINT_ADAPTIVE, params, timeout=timeout)
    print("Physical adaptive Y observation:", json.dumps(result, sort_keys=True), flush=True)
    require(result.get("safe_to_rollback") is True
            and result.get("reference_accepted") is False
            and result.get("y_untrusted") is True
            and result.get("kind") == "adaptive"
            and result.get("profile") == profile
            and result.get("first_budget") == profile["first_budget"],
            "Adaptive endpoint stop or cleanup unconfirmed")
    outcome = result.get("outcome")
    require(outcome in {"pair_observed", "no_trigger", "suspect_trigger"}
            and "error" not in result, "Adaptive observation failed")
    verdict = outcome
    if outcome == "pair_observed":
        span = result.get("commanded_span")
        halt_span = result.get("commanded_halt_span")
        require(type(span) in (float, int) and type(halt_span) in (float, int)
                and 0 < span <= halt_span + 1.e-9 <= policy.ceiling + 2.e-9,
                "Adaptive span or halt outside envelope")
        verdict = policy.assess(span, complete=True, cleanup_confirmed=True,
                                limit_coincident=result.get("limit_coincident") is not False)
        require(verdict != "fault", "Adaptive span failed validation")
    (STATE / "motion-pending").unlink()
    result["validation"] = verdict
    result["learned_reference"] = policy.learned
    print("Adaptive validation:", json.dumps(result, sort_keys=True), flush=True)
    return result


def learning_sample(result, profile):
    require(result is not None
            and result.get("kind") == "adaptive"
            and result.get("profile") == profile
            and result.get("outcome") == "pair_observed"
            and result.get("validation") in {"consistent", "review", "calibration_required"}
            and result.get("limit_coincident") is False
            and result.get("safe_to_rollback") is True
            and result.get("reference_accepted") is False
            and result.get("y_untrusted") is True
            and bool(result.get("final_release")),
            "Learning requires a complete adaptive pair with confirmed release and cleanup")
    return result["commanded_span"]


def propose_learned_policy(policy, samples):
    try:
        from verified_homing import VerificationError
    except ModuleNotFoundError as error:
        if error.name != "verified_homing":
            raise
        from offline.verified_homing import VerificationError
    try:
        return policy.propose(samples)
    except VerificationError as error:
        raise TrialError(str(error)) from error


def adaptive_checks(api, pid, profile, policy, count, timeout, deadline):
    spans = []
    first = None
    for run in range(1, count + 1):
        check_session_candidate(api, pid)
        if run == 1:
            settled_snapshot(api, True)
        else:
            settled_snapshot(api, True, after_adaptive_run=True)
            check_session_candidate(api, pid)
        require(time.monotonic() + timeout < deadline,
                "Adaptive check exceeds remaining session time")
        print(f"Adaptive bidirectional run {run}/{count}.", flush=True)
        result = adaptive_observation(api, profile, policy, timeout=timeout)
        verdict = result["validation"]
        if verdict in {"no_trigger", "suspect_trigger", "fault"}:
            return None, verdict
        span = learning_sample(result, profile)
        if policy.learned is not None and verdict != "consistent":
            return None, "reference mismatch"
        if spans and abs(span - spans[0]) > policy.tolerance + 1.e-9:
            return None, "run-to-run mismatch"
        if first is None:
            first = result
        spans.append(span)
    print("Adaptive check passed. Commanded spans:", spans, flush=True)
    return first, "passed"


def read_session_input(prompt, api, pid, motion_deadline):
    print(prompt, end="", flush=True)
    while time.monotonic() < motion_deadline:
        readable, _, _ = select.select([sys.stdin], [], [], 5)
        if readable:
            return input()
        check_session_candidate(api, pid)
    raise TrialError("Development motion window expired")


def check_session_candidate(api, pid):
    require(FENCE.exists() and stopped(ORIGINAL) and klippy_processes() == {pid},
            "Development session lost exclusive Klippy ownership")
    status = rpc(api, "info")
    require(status["process_id"] == pid and status["state"] == "ready",
            "Development candidate is no longer ready")


def live_y_acceptance(api, profile, policy, count, key, *, timeout, target=None, normal_gcode=False):
    from observer import ENDPOINT_VERIFY_Y
    params = {
        **({"target_y": target} if target is not None else {}),
        **({"normal_gcode": True} if normal_gcode else {}),
        "profile": profile, "extension": policy.extension, "tolerance": policy.tolerance,
        "learned": policy.learned, "count": count, "key": key,
    }
    result = protected_motion_rpc(api, ENDPOINT_VERIFY_Y, params, timeout=timeout)
    print("Live Y coordinate acceptance:", json.dumps(result, sort_keys=True), flush=True)
    require(result.get("safe_to_rollback") is True, "Y acceptance cleanup unconfirmed")
    runs = result.get("runs")
    require(isinstance(runs, list) and 0 < len(runs) <= count, "Y acceptance run results missing")
    if result.get("reference_accepted") is not True:
        require(result.get("reference_accepted") is False
                and all(run.get("reference_accepted") is False for run in runs),
                "Y acceptance failure outcome unconfirmed")
        (STATE / "motion-pending").unlink()
        raise TrialError("Y reference was rejected")
    require(len(runs) == count and
            all(run.get("reference_accepted") is (i == count - 1)
                and run.get("y_untrusted") is (i != count - 1)
                and run.get("safe_to_rollback") is True for i, run in enumerate(runs)),
            "Y acceptance run results unconfirmed")
    if normal_gcode:
        require(result.get("normal_gcode") is True, "Normal G-code execution unconfirmed")
    position = result.get("accepted_y")
    require(type(position) in (float, int) and policy.low <= position <= policy.high
            and position == runs[-1].get("accepted_y"), "Y acceptance position unconfirmed")
    status = rpc(api, "objects/query", {"objects": {"toolhead": ["homed_axes", "position"]}})["status"]["toolhead"]
    final = position if target is None else target
    if target is not None:
        traverse = result.get("traverse")
        require(isinstance(traverse, dict) and traverse.get("start_y") == position
                and traverse.get("target_y") == target and position < target < policy.high,
                "Y traverse completion unconfirmed")
    require(status["homed_axes"] == "y" and math.isclose(status["position"][1], final, abs_tol=1.e-9),
            "Candidate status does not confirm the published Y position")
    (STATE / "motion-pending").unlink()
    return final


def live_first_x(api, budget, key, *, timeout, opposite=None, extension=None, commissioning=False):
    from observer import ENDPOINT_X_FIRST
    params = {"key": key, "budget": budget}
    if opposite is not None:
        params["opposite_budget"] = opposite
    if extension is not None:
        params["extension"] = extension
    if commissioning:
        params["commissioning"] = True
    result = protected_motion_rpc(api, ENDPOINT_X_FIRST, params, timeout=timeout)
    print("Physical X endpoint observation:", json.dumps(result, sort_keys=True), flush=True)
    require(result.get("axis") == "x" and result.get("direction") == -1
            and result.get("budget") == budget
            and result.get("x_untrusted") is True and result.get("y_retained") is True
            and result.get("reference_accepted") is False
            and result.get("safe_to_rollback") is True
            and "error" not in result, "X endpoint observation stop or restoration unconfirmed")
    outcome = result.get("outcome")
    if opposite is None:
        require(result.get("leg_confirmed") is True and outcome in {"trigger", "no_trigger"},
                "X endpoint observation stop or restoration unconfirmed")
    else:
        legs = result.get("legs", [])
        require(result.get("opposite_ceiling") == opposite
                and (extension is None or result.get("search_extension") == extension)
                and 1 <= len(legs) <= 2
                and all(leg.get("leg_confirmed") is True for leg in legs)
                and (len(legs) == 1 or 0 < legs[1]["budget"] <= opposite)
                and outcome in {"pair_observed", "no_trigger", "suspect_trigger"}
                and (outcome != "pair_observed" or len(legs) == 2),
                "Paired X stop or ceiling unconfirmed")
    (STATE / "motion-pending").unlink()
    return result


def commission_x(api, pid, deadline, key, profile):
    policy = load_adaptive_policy(profile, adaptive_store_path("x"))
    speed = profile["mechanical_profile"]["speed"]
    timeout = 85 + 2 * policy.ceiling / speed
    samples = []
    first_start = None
    print(f"X ceiling {policy.ceiling:g} mm. X+ deducts the net inward release.")
    print("Watch both contacts on each pair. The next pair starts at the prior final release.")
    while True:
        action = read_session_input("1 Observe X pair  2 Preview and save  6 End: ",
                                    api, pid, deadline).strip()
        if action == "6":
            return
        if action == "1":
            print("Confirm Y is still in the corridor, Z is clear, and both seeks are contained "
                  "if either trigger is missed. Keep hands clear.")
            if read_session_input("1 Execute the X pair / anything else cancels: ",
                                  api, pid, deadline).strip() != "1":
                continue
            check_session_candidate(api, pid)
            require(time.monotonic() + timeout < deadline, "X commissioning exceeds remaining session time")
            report = live_first_x(api, policy.ceiling, key, timeout=timeout, opposite=policy.ceiling,
                                  extension=policy.extension, commissioning=True)
            if (report["outcome"] != "pair_observed" or report.get("limit_coincident") is not False
                    or not report.get("final_release")):
                print("X pair was inconclusive. Ending commissioning.", flush=True)
                return
            span = report["commanded_span"]
            verdict = policy.assess(span, complete=True, cleanup_confirmed=True)
            print(f"Commanded X span {span:.6f} mm (working span {policy.span:g} mm), comparison {verdict}.")
            if policy.learned is not None:
                if verdict != "consistent":
                    print("X comparison failed. Preserving the saved reference.", flush=True)
                return
            start = report["legs"][0]["start"]
            if samples and start == first_start:
                print("The start matches the first sample. This pair does not count.")
                continue
            if len(samples) >= 2:
                print("Two samples are recorded. Review them with option 2.")
                continue
            if read_session_input("1 Confirm both physical contacts and a distinct safe start "
                                  "/ anything else discards the sample: ",
                                  api, pid, deadline).strip() == "1":
                if not samples:
                    first_start = start
                samples.append(span)
                print("Operator-confirmed X samples:", samples, flush=True)
        elif action == "2" and policy.learned is None:
            try:
                proposed = propose_learned_policy(policy, samples)
            except (TrialError, ValueError) as error:
                print(error, flush=True)
                continue
            print(f"Proposed X reference {proposed.learned:.6f} mm. "
                  f"Sample spread {max(samples) - min(samples):.6f} mm. "
                  f"Difference from configured working span {proposed.learned - policy.span:+.6f} mm.")
            if read_session_input("1 Save the X comparison reference / anything else cancels: ",
                                  api, pid, deadline).strip() == "1":
                check_session_candidate(api, pid)
                save_adaptive_policy(profile, proposed, adaptive_store_path("x"), samples=tuple(samples))
                policy = proposed
                print("X reference saved. Select 1 for a fresh comparison or 6 to finish.", flush=True)


def live_x_acceptance(api, key, proposal, *, deadline):
    from observer import ENDPOINT_ADAPTIVE_CONFIG, ENDPOINT_X_ACCEPT, RELEASE_DISTANCE
    from verified_homing import AdaptiveSpan, released_position

    anchor = proposal["anchor"]
    upper = proposal["candidate_x_max"]
    learned = proposal["learned_span"]
    tolerance = proposal["comparison_tolerance"]
    ceiling = proposal["search_ceiling"]
    extension = ceiling - (upper - anchor)
    policy = AdaptiveSpan(anchor, upper, extension, tolerance, learned)
    released_position(policy, anchor, -1, 1, learned, -RELEASE_DISTANCE, require_working_fit=True)
    profile = rpc(api, ENDPOINT_ADAPTIVE_CONFIG, {"axis": "x", "extension": extension,
                                                 "tolerance": tolerance})
    observed = proposal["observed_motion"]
    mechanical = profile["mechanical_profile"]
    require(profile["low"] == anchor and profile["high"] == upper
            and (mechanical["speed"], mechanical["sgthrs"], mechanical["release_speed"],
                 mechanical["release_settle"]) ==
                (observed["speed"], observed["sgthrs"], observed["release_speed"], observed["release_settle"]),
            "Candidate X settings differ from the witnessed proposal")
    timeout = 85 + 2 * ceiling / mechanical["speed"]
    require(time.monotonic() + timeout < deadline, "X acceptance exceeds remaining session time")
    result = protected_motion_rpc(api, ENDPOINT_X_ACCEPT, {
        "key": key, "extension": extension, "tolerance": tolerance, "learned": learned,
        "profile": profile, "x_max": upper,
    }, timeout=timeout)
    print("Live XY acceptance:", json.dumps(result, sort_keys=True), flush=True)
    require(result.get("safe_to_rollback") is True and result.get("y_retained") is True,
            "X acceptance cleanup or Y retention unconfirmed")
    if result.get("reference_accepted") is False and result.get("homed_axes") == "y":
        (STATE / "motion-pending").unlink()
        raise TrialError("X comparison rejected the reference")
    require(result.get("reference_accepted") is True and result.get("homed_axes") == "xy",
            "X publication unconfirmed")
    status = rpc(api, "objects/query", {"objects": {"toolhead": ["homed_axes", "position"]}})["status"]["toolhead"]
    require(status["homed_axes"] == "xy" and status["position"][:2] == [result["accepted_x"], result["park_y"]],
            "Final candidate XY readback differs from the accepted coordinates")
    (STATE / "motion-pending").unlink()
    return status["position"][:2]


def live_z_handoff(api, key, *, deadline):
    from observer import ENDPOINT_Z_HANDOFF

    timeout = 135
    require(time.monotonic() + timeout < deadline, "Native Z handoff exceeds remaining session time")
    result = protected_motion_rpc(api, ENDPOINT_Z_HANDOFF, {"key": key}, timeout=timeout)
    print("Native Z handoff:", json.dumps(result, sort_keys=True), flush=True)
    require(result.get("safe_to_rollback") is True and result.get("homed_axes") == "xyz",
            "Native Z homing or cleanup unconfirmed")
    status = rpc(api, "objects/query", {"objects": {"toolhead": ["homed_axes", "position"]}})["status"]["toolhead"]
    require(status["homed_axes"] == "xyz" and status["position"][:3] == result["position"],
            "Final candidate XYZ readback differs from the native homing result")
    (STATE / "motion-pending").unlink()
    return status["position"][:3]


def live_cold_start(api, key, xyz, *, deadline):
    from observer import ENDPOINT_COLD_START

    require(time.monotonic() + 12 < deadline, "Cold START_PRINT exceeds remaining session time")
    def check_heaters():
        status = rpc(api, "objects/query", {"objects": {name: ["target"] for name in HEATERS}})["status"]
        require(all(status.get(name, {}).get("target") == 0 for name in HEATERS),
                "Cold START_PRINT requires zero heater targets")

    check_heaters()
    result = rpc_once(api, ENDPOINT_COLD_START, {"key": key}, timeout=8)
    print("Cold START_PRINT:", json.dumps(result, sort_keys=True), flush=True)
    require(result == {"homed_axes": "xyz", "position": xyz,
                       "mesh": "default", "cold_start_pass": True},
            "Cold START_PRINT result unconfirmed")
    check_heaters()


def development_session(api, pid, motion_deadline, *, acceptance_key=""):
    from observer import (BUDGET, CURRENT, SPEED, THRESHOLD, PAIR_BUDGET,
                          RELEASE_DISTANCE, RELEASE_SPEED, RELEASE_SETTLE)

    budget = BUDGET
    latest = None
    can_release = False
    negative_observed = False
    adaptive_profile = None
    adaptive_policy = None
    learning_samples = []
    reviewed_pair = None
    double_check = False
    while True:
        if LIVE_X_PROPOSAL is not None:
            print("5 Status  6 End  9 Configure adaptive Y  13 Select adaptive mode")
            print("20 Verify Y, park, then accept the approved X reference")
        else:
            print(f"Independent Y+ / Y- settings: {budget:g} mm, {SPEED:g} mm/s, {CURRENT:g} A, SGTHRS {THRESHOLD}")
            print("1 Observe Y+  2 Set independent search ceiling  3 Release XY  4 Latest  5 Status  6 End session")
            print("7 Observe Y-  8 Observe combined Y+ / release / Y- (requires independent Y- trigger)")
            print("9 Configure adaptive Y  10 Observe adaptive Y")
            print("11 Review latest pair for learning  12 Review and save learned span")
            print("13 Select adaptive mode (current: " + ("Always double-check" if double_check else "Auto") + ")")
            if acceptance_key:
                print("14 Verify and publish Y for stationary inspection  15 Verify and traverse Y+")
                print("16 Verify through normal G-code and park Y in the corridor")
                print("17 Park verified Y, then observe X−  18 Verify Y and observe both X endpoints")
                print("19 Commission or compare an X reference")
        try:
            choice = read_session_input("Artsy> ", api, pid, motion_deadline).strip()
        except EOFError:
            print("Attendance channel closed. Ending session.", flush=True)
            return
        if choice == "6":
            return
        if LIVE_X_PROPOSAL is not None and choice not in {"5", "9", "13", "20"}:
            print("Select a menu number.")
            continue
        if choice == "2":
            try:
                requested = float(read_session_input(f"Search ceiling in mm (up to {BUDGET:g}): ",
                                                     api, pid, motion_deadline))
            except ValueError:
                print("Enter a finite positive distance within the approved ceiling.")
                continue
            except EOFError:
                return
            if math.isfinite(requested) and 0 < requested <= BUDGET:
                budget = requested
                print(f"Search ceiling set to {budget:g} mm.", flush=True)
            else:
                print("Search ceiling unchanged.", flush=True)
            continue
        if choice == "4":
            print("Latest observation:", json.dumps(latest, sort_keys=True), flush=True)
            continue
        if ((choice not in {"1", "3", "5", "7", "8", "9", "10", "11", "12", "13"}
                and (choice not in {"14", "15", "16", "17", "18", "19", "20"} or not acceptance_key))
                or (choice == "20" and LIVE_X_PROPOSAL is None)):
            print("Select a menu number.")
            continue
        check_session_candidate(api, pid)
        if choice != "5":
            require(time.monotonic() < motion_deadline, "Development motion window expired")
        if choice == "5":
            print("Candidate ready. Original fenced. Y reference remains untrusted.", flush=True)
        elif choice == "3":
            if not can_release:
                print("XY release is available after a healthy observation.")
                continue
            result = protected_motion_rpc(api, "kvh/release_artsy_xy")
            require(result.get("released") is True, "XY release unconfirmed")
            (STATE / "motion-pending").unlink()
            can_release = False
            print("Native XY disable completed. Confirm both motors are free before repositioning by hand. Preserve Z.", flush=True)
        elif choice == "9":
            from observer import ENDPOINT_ADAPTIVE_CONFIG
            try:
                raw = read_session_input(
                    "Extension added to active Y span (mm, blank cancels): ",
                    api, pid, motion_deadline).strip()
                if not raw:
                    continue
                try:
                    extension = float(raw)
                except ValueError:
                    extension = math.nan
                if not math.isfinite(extension) or extension < 0:
                    print("Enter a finite, nonnegative extension in mm.")
                    continue
                raw = read_session_input("Span comparison tolerance in mm (blank cancels): ",
                                         api, pid, motion_deadline).strip()
                if not raw:
                    continue
                try:
                    tolerance = float(raw)
                except ValueError:
                    tolerance = math.nan
                if not math.isfinite(tolerance) or tolerance < 0:
                    print("Enter a finite, nonnegative tolerance in mm. It does not set travel distance.")
                    continue
            except EOFError:
                return
            adaptive_profile = rpc(api, ENDPOINT_ADAPTIVE_CONFIG,
                                   {"extension": extension, "tolerance": tolerance})
            latest = None
            learning_samples.clear()
            reviewed_pair = None
            try:
                adaptive_policy = load_adaptive_policy(adaptive_profile, adaptive_store_path())
            except (TrialError, ValueError) as error:
                adaptive_policy = None
                print(f"Adaptive reference unavailable: {error}", flush=True)
                continue
            print("Adaptive active rail:", json.dumps(adaptive_profile, sort_keys=True), flush=True)
            print("Learned span:", adaptive_policy.learned, flush=True)
        elif choice == "10":
            if adaptive_policy is None:
                print("Configure adaptive Y with option 9 first.")
                continue
            count = 2 if double_check or adaptive_policy.learned is None else 1
            print(f"This check requests {count} complete bidirectional run(s). "
                  "A second run starts automatically from the first inward-release position.")
            print("Confirm both intended contacts, fixed X/Z clearance, and missed-trigger containment "
                  "for every seek and release. Keep hands clear until the menu returns.")
            print(f"Active span {adaptive_policy.span:g} mm + extension {adaptive_policy.extension:g} mm "
                  f"= {adaptive_policy.ceiling:g} mm maximum first seek per run.")
            print("The opposite allowance subtracts net inward displacement and rounds down to a motor step.")
            if read_session_input("1 Execute adaptive check / anything else cancels: ",
                                  api, pid, motion_deadline).strip() != "1":
                continue
            speed = adaptive_profile["mechanical_profile"]["speed"]
            timeout = 40 + 2 * (adaptive_policy.ceiling / speed)
            if time.monotonic() + count * timeout >= motion_deadline:
                print("Adaptive check needs more time than remains in this attended session.")
                continue
            latest, verdict = adaptive_checks(api, pid, adaptive_profile, adaptive_policy,
                                              count, timeout, motion_deadline)
            can_release = True
            if verdict != "passed":
                learning_samples.clear()
                print(f"Adaptive check failed: {verdict}. Y remains untrusted.", flush=True)
                if verdict != "no_trigger":
                    return
        elif choice == "13":
            mode = read_session_input("1 Auto / 2 Always double-check / anything else cancels: ",
                                      api, pid, motion_deadline).strip()
            if mode in {"1", "2"}:
                double_check = mode == "2"
        elif choice == "11":
            if adaptive_policy is None or latest is reviewed_pair:
                print("Run a new adaptive pair before reviewing a learning sample.")
                continue
            try:
                span = learning_sample(latest, adaptive_profile)
            except TrialError as error:
                print(error, flush=True)
                continue
            print(f"First run from the selected start: {span:.6f} mm commanded span.")
            if read_session_input(
                    "1 Confirm both contacts were seen and the safe start differs from prior samples "
                    "/ anything else cancels: ", api, pid, motion_deadline).strip() != "1":
                continue
            learning_samples.append(span)
            reviewed_pair = latest
            print("Operator-confirmed learning samples:", learning_samples, flush=True)
        elif choice == "12":
            if adaptive_policy is None:
                print("Configure adaptive Y with option 9 first.")
                continue
            try:
                proposed = propose_learned_policy(adaptive_policy, learning_samples)
            except (TrialError, ValueError) as error:
                print(error, flush=True)
                continue
            print(f"Proposed reference {proposed.learned:.6f} mm from {len(learning_samples)} "
                  f"samples ({min(learning_samples):.6f}–{max(learning_samples):.6f} mm). "
                  f"Current learned reference: {adaptive_policy.learned}.")
            if read_session_input("1 Save this comparison reference / anything else cancels: ",
                                  api, pid, motion_deadline).strip() != "1":
                continue
            check_session_candidate(api, pid)
            save_adaptive_policy(adaptive_profile, proposed, adaptive_store_path(),
                                 samples=tuple(learning_samples))
            adaptive_policy = proposed
            print(f"Saved learned comparison span {proposed.learned:.6f} mm.", flush=True)
            learning_samples.clear()
        elif choice in {"14", "15", "16", "17", "18", "19", "20"}:
            if adaptive_policy is None or adaptive_policy.learned is None:
                print("Configure adaptive Y with an approved saved reference first.")
                continue
            count = 2 if double_check else 1
            speed = adaptive_profile["mechanical_profile"]["speed"]
            timeout = 5 + count * (40 + 2 * adaptive_policy.ceiling / speed)
            target = None
            if choice in {"15", "16", "17", "18", "19", "20"}:
                from observer import ARTSY_Y_PARK, TRAVERSE_SPEED
            if choice in {"16", "17", "18", "19", "20"}:
                target = ARTSY_Y_PARK
                timeout += 10 + adaptive_policy.span / min(TRAVERSE_SPEED, speed)
                print(f"After verified Y, issue one normal G1 to Y={target:g} mm. X and Z stay fixed.")
            elif choice == "15":
                raw = read_session_input("Clearance to leave before the configured Y+ limit (mm): ",
                                         api, pid, motion_deadline).strip()
                try:
                    margin = float(raw)
                except ValueError:
                    print("Traverse cancelled. Enter a positive clearance in mm.")
                    continue
                target = adaptive_policy.high - margin
                if not adaptive_policy.low < target < adaptive_policy.high:
                    print("Traverse cancelled. The target must be strictly inside the Y range.")
                    continue
                traverse_speed = min(TRAVERSE_SPEED, speed)
                timeout += 10 + adaptive_policy.span / traverse_speed
                print(f"After acceptance, automatically traverse once at {traverse_speed:g} mm/s "
                      f"to Y={target:g} mm ({margin:g} mm inside Y+). "
                      "The exact starting coordinate and displacement depend on the verified result.")
            print(f"Y acceptance requests {count} bidirectional run(s), with a "
                  f"{adaptive_policy.ceiling:g} mm first-seek ceiling per run.")
            print("Confirm both intended contacts, fixed X/Z clearance, missed-trigger containment "
                  "and power-cutoff access. Keep clear throughout all seeks and releases.")
            if read_session_input("1 Start displayed Y sequence / anything else cancels: ",
                                  api, pid, motion_deadline).strip() != "1":
                continue
            check_session_candidate(api, pid)
            settled_snapshot(api, True, after_adaptive_run=True)
            require(time.monotonic() + timeout < motion_deadline,
                    "Y acceptance exceeds remaining session time")
            position = live_y_acceptance(api, adaptive_profile, adaptive_policy,
                                         count, acceptance_key, timeout=timeout, target=target,
                                         normal_gcode=choice in {"16", "17", "18", "19", "20"})
            if choice == "20":
                print(f"Y is parked at {position:g}. X working maximum {LIVE_X_PROPOSAL['candidate_x_max']:g} mm, "
                      f"witnessed span {LIVE_X_PROPOSAL['learned_span']:g} mm, "
                      f"X seek ceiling {LIVE_X_PROPOSAL['search_ceiling']:g} mm.")
                print("Confirm containment of both X seeks, both inward releases and clear Z. Keep hands clear.")
                if read_session_input("1 Compare and accept X / anything else ends session: ",
                                      api, pid, motion_deadline).strip() != "1":
                    return
                check_session_candidate(api, pid)
                xpos, ypos = live_x_acceptance(api, acceptance_key, LIVE_X_PROPOSAL, deadline=motion_deadline)
                print(f"Verified XY readback: X={xpos:.6f}, Y={ypos:.6f}, homed_axes=xy.", flush=True)
                print("The next action moves X inward at fixed Y and Z, lifts Z 15 mm, then runs native "
                      "BDsensor Z homing including its retract. Confirm the full XY sweep is clear at "
                      "the present height, clearance for the lift and probe approach, acceptable native "
                      "missed-trigger exposure, and access to the power cutoff.")
                if read_session_input("1 Park inboard and home Z / anything else ends session: ",
                                      api, pid, motion_deadline).strip() != "1":
                    return
                check_session_candidate(api, pid)
                xpos, ypos, zpos = live_z_handoff(api, acceptance_key, deadline=motion_deadline)
                print(f"Verified XYZ readback: X={xpos:.6f}, Y={ypos:.6f}, Z={zpos:.6f}, homed_axes=xyz.",
                      flush=True)
                if read_session_input("1 Check existing START_PRINT cold / anything else ends session: ",
                                      api, pid, motion_deadline).strip() == "1":
                    check_session_candidate(api, pid)
                    live_cold_start(api, acceptance_key, [xpos, ypos, zpos], deadline=motion_deadline)
                return
            if choice in {"17", "18", "19"}:
                print(f"Verified Y parked at {position:.6f} mm. X and Z have stayed fixed.", flush=True)
                settings = rpc(api, "objects/query", {"objects": {"configfile": ["settings"]}})
                rail = settings["status"]["configfile"]["settings"]["stepper_x"]
                x_span = rail["position_max"] - rail["position_min"]
                x_speed = rail["homing_speed"]
                paired_x = choice in {"18", "19"}
                prompt = (f"Total X search ceiling in mm (active span {x_span:g} plus any extension; "
                          "blank ends session): " if paired_x else
                          "Authorized X− travel ceiling from this pose (mm, blank ends session): ")
                raw = read_session_input(prompt, api, pid, motion_deadline).strip()
                if not raw:
                    return
                try:
                    x_budget = float(raw)
                except ValueError:
                    x_budget = math.nan
                valid_budget = (x_budget >= x_span if paired_x else 0. < x_budget <= x_span)
                if not valid_budget or not math.isfinite(x_budget) or not math.isfinite(x_speed) or x_speed <= 0.:
                    print("Invalid X travel ceiling. Ending session.", flush=True)
                    return
                opposite = x_budget if paired_x else None
                extension = x_budget - x_span if paired_x else None
                if choice == "19":
                    from observer import ENDPOINT_ADAPTIVE_CONFIG
                    raw = read_session_input("X span comparison tolerance (mm, blank ends session): ",
                                             api, pid, motion_deadline).strip()
                    try:
                        x_tolerance = float(raw)
                    except ValueError:
                        return
                    require(math.isfinite(x_tolerance) and x_tolerance >= 0., "Invalid X comparison tolerance")
                    x_profile = rpc(api, ENDPOINT_ADAPTIVE_CONFIG, {
                        "axis": "x", "extension": extension, "tolerance": x_tolerance,
                    })
                    commission_x(api, pid, motion_deadline, acceptance_key, x_profile)
                    return
                if paired_x:
                    print(f"X− ≤ {x_budget:g} mm ({x_span:g} mm span + {extension:g} mm extension). "
                          f"After the {RELEASE_DISTANCE:g} mm inward release, X+ uses the same ceiling "
                          "minus net inward displacement, rounded down to a motor step. "
                          f"Seek speed is {x_speed:g} mm/s.")
                else:
                    print(f"One X− seek up to {x_budget:g} mm at {x_speed:g} mm/s.")
                print("Confirm Z clearance and safe exposure if a trigger never arrives. Keep hands clear.")
                print("After the seek, keep Y in the corridor until X is back in the clear region.")
                if read_session_input("1 Execute the displayed X sequence / anything else ends session: ",
                                      api, pid, motion_deadline).strip() != "1":
                    return
                check_session_candidate(api, pid)
                timeout = 40 + x_budget / x_speed
                if opposite is not None:
                    timeout += 45 + opposite / x_speed
                require(time.monotonic() + timeout < motion_deadline,
                        "X observation exceeds remaining session time")
                result = live_first_x(api, x_budget, acceptance_key, timeout=timeout,
                                     opposite=opposite, extension=extension)
                if result.get("limit_coincident") or result["outcome"] == "suspect_trigger":
                    print("X trigger was near the limit. Treat it as inconclusive.", flush=True)
                elif opposite is not None and result["outcome"] == "pair_observed":
                    print(f"Observed commanded X span: {result['commanded_span']:.6f} mm.", flush=True)
                return
            if target is not None:
                print(f"Completed traverse at reported Y={position:.6f} mm. Starting rollback.", flush=True)
                return
            print(f"Published Y = {position:.6f} mm. Inspect position without touching the toolhead.",
                  flush=True)
            while read_session_input("6 End session and restore original Klipper: ",
                                     api, pid, motion_deadline).strip() != "6":
                pass
            return
        elif choice == "8":
            if not negative_observed:
                print("Combined observation is blocked until an independent Y- trigger is observed.")
                continue
            print(f"Combined: Y+ ceiling {budget:g} mm; inward release {RELEASE_DISTANCE:g} mm "
                  f"at {RELEASE_SPEED:g} mm/s; settle {RELEASE_SETTLE:g} s; then Y-.")
            print("Confirm intended contacts, clear initial pose and both swept paths at fixed X/Z.")
            print("The first trigger may be false. Confirm containment of missed triggers in BOTH legs.")
            print("A confirmed Y- trigger is followed by a 5 mm inward release. Do not touch or reposition the toolhead during the combined sequence.")
            try:
                second_budget = float(read_session_input(
                    f"Select opposite-leg ceiling in mm (up to {PAIR_BUDGET:g}; blank cancels): ",
                    api, pid, motion_deadline))
            except ValueError:
                print("Combined observation cancelled.")
                continue
            except EOFError:
                return
            if not math.isfinite(second_budget) or not 0 < second_budget <= PAIR_BUDGET:
                print("Combined observation cancelled: invalid opposite-leg ceiling.")
                continue
            check_session_candidate(api, pid)
            require(time.monotonic() < motion_deadline, "Development motion window expired")
            settled_snapshot(api, True)
            latest = pair_observation(api, budget, second_budget)
            if latest["outcome"] != "pair_observed":
                print("Combined observation incomplete. Ending session without accepting Y.")
                return
            can_release = True
        else:
            # One cheap admission snapshot per seek, without a manifest scan.
            settled_snapshot(api, True)
            if choice == "7":
                latest = endpoint_observation(api, budget, direction=-1)
                if latest["outcome"] == "trigger":
                    negative_observed = True
            else:
                latest = endpoint_observation(api, budget)
            can_release = True


def switch(phase4a=False, development=False):
    require(not os.path.lexists(NATIVE_MASK), "Native installation owns the staged Klipper tree")
    motion_deadline = time.monotonic() + 19 * 60 if development else None
    require(not any(p.exists() for p in (DROPIN, FENCE, ARMED)), "An earlier trial fence exists")
    require(property_of(CANDIDATE, "LoadState") == "not-found" and not queued(CANDIDATE),
            "Candidate unit already exists")
    require(not property_of(ORIGINAL, "DropInPaths"), "Original service drop-ins changed")
    print("Preflight: checking the staged Klipper revision, source and manifest.", flush=True)
    check_inputs()
    if LIVE_X_PROPOSAL is not None:
        require(development and phase4a and LIVE_Y_ACCEPTANCE, "X limit requires an authorized development session")
        upper = LIVE_X_PROPOSAL["candidate_x_max"]
        require(type(upper) in (float, int) and math.isfinite(upper)
                and LIVE_X_PROPOSAL["anchor"] == -34. and -34. < upper < 249.5,
                "Invalid Artsy candidate X limit")
    launcher = ["-I", "-B", str(phase4a_launcher())] if phase4a else []
    print("Reviewed staged manifest verified; checking original host status.", flush=True)
    original_pid = ready(ORIGINAL, ORIG_SRC, ORIG_PY, ORIG_CFG, ORIG_SOCK, 8)
    check_moonraker(original_pid, 5)
    if development:
        original = development_original_snapshot(original_pid)
    elif phase4a:
        original = settled_snapshot(ORIG_SOCK, historical_ebb=True)
    else:
        original = observe_original(original_pid)
    stamp = time.time_ns()
    # Keep endpoints from a terminated prior attempt intact for diagnosis.
    candidate_socket = NEW_SOCK.with_name(f"phase3c-{stamp}.sock")
    candidate_pty = NEW_PTY.with_name(f"phase3c-{stamp}.serial")
    require(len(os.fsencode(candidate_socket)) < 108
            and not any(os.path.lexists(path) for path in (candidate_socket, candidate_pty)),
            "Candidate attempt endpoints are unavailable")
    (STATE / "baseline").write_text(json.dumps(original))
    fence_original()
    systemctl("stop", ORIGINAL, deadline=35)
    require(FENCE.exists() and stopped(ORIGINAL) and not klippy_processes(),
            "Original Klippy teardown could not be established")
    # Keep the existing transition marker for prior-attempt recovery.
    print("Original fenced and stopped. Starting one bounded stationary candidate.", flush=True)
    (STATE / "candidate-start").write_text(str(stamp) + "\n")
    began = time.monotonic()
    candidate_runtime = "21min" if development else "55s"
    session_env = ["--setenv=KVH_ARTSY_SESSION=1"] if development else []
    acceptance_key = os.urandom(24).hex() if development and LIVE_Y_ACCEPTANCE else ""
    if acceptance_key:
        session_env.append(f"--setenv=KVH_ARTSY_ACCEPTANCE_KEY={acceptance_key}")
    if LIVE_X_PROPOSAL is not None:
        session_env.append(f"--setenv=KVH_ARTSY_X_MAX={upper:.12g}")
    command("/usr/bin/systemd-run", "--quiet", f"--unit={CANDIDATE}",
            "--property=Type=exec", "--property=Restart=no",
            f"--property=RuntimeMaxSec={candidate_runtime}", *session_env,
            "--property=TimeoutStopSec=8s", "--property=KillMode=control-group",
            "--property=UMask=0077", "--property=User=biqu",
            f"--property=WorkingDirectory={NEW_SRC}", f"--setenv=HOME={HOME}",
            str(NEW_PY), *launcher, str(NEW_SRC / "klippy/klippy.py"), str(NEW_CFG),
            "-I", str(candidate_pty), "-l", str(candidate_log(stamp)), "-a", str(candidate_socket))
    pid = ready(CANDIDATE, NEW_SRC, NEW_PY, NEW_CFG, candidate_socket, 40 if development else 24,
                log=candidate_log(stamp), began=began)
    if phase4a:
        compare(original, settled_snapshot(candidate_socket, True, fresh_observer=True),
                same_connection=False)
        require(klippy_processes() == {pid} and FENCE.exists() and stopped(ORIGINAL),
                "Physical observation process isolation changed")
        if development:
            if acceptance_key:
                development_session(candidate_socket, pid, motion_deadline, acceptance_key=acceptance_key)
            else:
                development_session(candidate_socket, pid, motion_deadline)
            print("Motion session ended. Restoring original Klipper and collecting the report.", flush=True)
            (STATE / "session-complete").touch()
        else:
            endpoint_observation(candidate_socket)
        return
    first = settled_snapshot(candidate_socket, True)
    report_snapshot("Candidate first sample:", first)
    compare(original, first, same_connection=False)
    time.sleep(4)
    require(ready(CANDIDATE, NEW_SRC, NEW_PY, NEW_CFG, candidate_socket, 3) == pid
            and FENCE.exists() and stopped(ORIGINAL), "Stationary process isolation changed")
    second = snapshot(candidate_socket, True)
    report_snapshot("Candidate second sample:", second)
    if verify_stationary_pair(first, second, candidate_socket, candidate=True) is not second:
        require(ready(CANDIDATE, NEW_SRC, NEW_PY, NEW_CFG, candidate_socket, 3) == pid
                and FENCE.exists() and stopped(ORIGINAL), "Stationary process isolation changed")
    print("PASS: stationary host checks. Owner physical observation still required.", flush=True)
    (STATE / "measurement-pass").touch()


def rollback():
    if not ARMED.exists():
        restore_observer_source()
        print("Rollback: preflight ended before service changes.", flush=True)
        return
    if property_of(CANDIDATE, "LoadState") != "not-found" or queued(CANDIDATE):
        systemctl("stop", CANDIDATE, deadline=16)
    require(stopped(CANDIDATE), "Candidate stop unconfirmed; original remains fenced")
    print("Rollback: candidate unit stopped. Checking Klippy process exclusivity.", flush=True)
    restore_observer_source()
    require(not (STATE / "motion-pending").exists(),
            "Native observation stop or restoration unconfirmed; original remains fenced")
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
    startup = {}
    if not original_pid:
        startup = {"log": ORIG_LOG, "since": time.time(), "began": time.monotonic()}
        systemctl("start", ORIGINAL, deadline=20)
    print("Rollback: original unit start completed; checking readiness and measurements.", flush=True)
    restored = ready(ORIGINAL, ORIG_SRC, ORIG_PY, ORIG_CFG, ORIG_SOCK, 30, **startup)
    baseline = json.loads((STATE / "baseline").read_text())
    actual = settled_snapshot(ORIG_SOCK, fresh_rollback=bool(startup))
    report_snapshot("Restored original:", actual)
    compare(baseline, actual, same_connection=False)
    check_moonraker(restored, 20)
    print("PASS: original Klippy ready alone and Moonraker reconnected.", flush=True)


def archive_prior_attempt():
    require(not STATE.is_symlink() and STATE.is_dir() and STATE.stat().st_uid == os.geteuid(),
            "Prior trial directory is not trusted")
    require(not os.path.lexists(DROPIN) and not os.path.lexists(FENCE),
            "Prior trial left a service fence or job")
    files = {path.name for path in STATE.iterdir()}
    require(all(path.is_file() and not path.is_symlink() and path.stat().st_uid == os.geteuid()
                for path in STATE.iterdir()), "Prior trial files are not trusted")
    basic = {"worker.py", "report"}
    allowed = basic | {"result", "attempt", "baseline", "rollback-armed", "candidate-start",
                       "measurement-pass", "session-complete"}
    observer_files = {"phase4a", "observer.py", "verified_homing.py", "legacy.patch", "development-session", "candidate-x.cfg"}
    require(basic <= files <= allowed | observer_files, "Prior trial has unexpected or missing evidence")
    result = (STATE / "result").read_text().strip() if "result" in files else None
    report = (STATE / "report").read_text().splitlines()
    preflight_only = (files <= basic | {"result", "attempt"} | observer_files and result == "trial-failed"
                      and "Rollback: preflight ended before service changes." in report)
    interrupted_report = (result is None
                          and {"development-session", "session-complete", "candidate-start"} <= files
                          and "Rollback: candidate unit stopped. Checking Klippy process exclusivity." in report
                          and "Rollback: original unit start completed; checking readiness and measurements." in report)
    ran_candidate = ({"baseline", "rollback-armed"} <= files
                     and (result in {"pass", "session-complete", "trial-failed", "rollback-unconfirmed"}
                          or interrupted_report)
                     and "Original fenced and stopped. Starting one bounded stationary candidate." in report)
    require(preflight_only or ran_candidate, "Prior trial outcome is not eligible for archival")
    require(not queued(SUPERVISOR) and (property_of(SUPERVISOR, "LoadState") == "not-found"
            or (stopped(SUPERVISOR) and property_of(SUPERVISOR, "ControlPID") == "0")),
            "Prior supervisor still has work")
    require(property_of(CANDIDATE, "LoadState") == "not-found" and not queued(CANDIDATE)
            and not queued(ORIGINAL), "Prior trial left a service fence or job")
    original_pid = ready(ORIGINAL, ORIG_SRC, ORIG_PY, ORIG_CFG, ORIG_SOCK, 8)
    if ran_candidate:
        check_moonraker(original_pid, 8)
    if property_of(SUPERVISOR, "ActiveState") == "failed":
        try:
            systemctl("reset-failed", SUPERVISOR)
        except TrialError:
            if property_of(SUPERVISOR, "LoadState") != "not-found":
                raise
    end = time.monotonic() + 5
    while property_of(SUPERVISOR, "LoadState") != "not-found":
        require(time.monotonic() < end, "Prior supervisor could not unload")
        time.sleep(0.25)
    STATE.rename(STATE.with_name(f"{STATE.name}.archived-{time.time_ns()}"))
    print("Verified original host alone and archived previous attempt.", flush=True)


def submit(payload, attempt, phase4a=False, development=False):
    require(len(attempt) <= 64 and attempt.isalnum(), "Invalid trial identifier")
    lock = STATE.with_name(f"{STATE.name}.submit.lock")
    fd = os.open(lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as handle:
        metadata = os.fstat(handle.fileno())
        require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == os.geteuid()
                and not metadata.st_mode & 0o077, "Unsafe trial submission lock")
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(not os.path.lexists(NATIVE_MASK), "Native installation owns the staged Klipper tree")
        if development:
            start_supervisor(payload, attempt, phase4a=True, development=True)
        elif phase4a:
            start_supervisor(payload, attempt, phase4a=True)
        else:
            start_supervisor(payload, attempt)


def start_supervisor(payload, attempt, phase4a=False, development=False):
    if os.path.lexists(STATE):
        archive_prior_attempt()
    STATE.mkdir(mode=0o750)  # Existence blocks duplicate submissions.
    account = pwd.getpwnam("biqu")
    os.chown(STATE, 0, account.pw_gid)
    STATE.chmod(0o750)
    (STATE / "attempt").write_text(attempt + "\n")
    if phase4a:
        (STATE / "phase4a").touch(exist_ok=False)
    if development:
        (STATE / "development-session").touch(exist_ok=False)
    worker = STATE / "worker.py"
    worker.write_bytes(base64.b64decode(payload, validate=True))
    worker.chmod(0o600)
    log = STATE / "report"
    log.touch(mode=0o640)
    os.chown(log, 0, account.pw_gid)
    python = "/usr/bin/python3"
    if development:
        # The worker needs its own cooked terminal for menu line editing.
        # PID 1 retains ExecStopPost even if the SSH client or worker exits.
        # Rollback owns its report file. It must not depend on the interactive relay.
        stop_post = (f"/bin/sh -c 'exec {python} -I -B {worker} rollback-session "
                     "</dev/null >/dev/null 2>&1'")
        args = ["/usr/bin/systemd-run", "--quiet", "--pty", "--wait",
                f"--unit={SUPERVISOR}", "--property=Type=exec",
                "--property=RuntimeMaxSec=20min", "--property=TimeoutStopSec=120s",
                "--property=KillMode=control-group", f"--property=ExecStopPost={stop_post}",
                python, "-I", "-B", str(worker), "development-session"]
        with subprocess.Popen(args) as relay:
            while relay.poll() is None:
                if (STATE / "result").is_file():
                    # PID 1 already finished rollback and published its final outcome.
                    try:
                        relay.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        print("Rollback result recorded. Closing the terminal relay.", flush=True)
                        relay.terminate()
                        try:
                            relay.wait(timeout=2)
                        except subprocess.TimeoutExpired:
                            relay.kill()
                    break
                time.sleep(0.25)
            if relay.returncode and not (STATE / "result").is_file():
                raise subprocess.CalledProcessError(relay.returncode, args)
        return
    command("/usr/bin/systemd-run", "--quiet", "--no-block", f"--unit={SUPERVISOR}",
            "--property=Type=exec", "--property=RuntimeMaxSec=110s",
            "--property=TimeoutStopSec=120s", "--property=KillMode=control-group",
            f"--property=StandardOutput=append:{log}", f"--property=StandardError=append:{log}",
            f"--property=ExecStopPost={python} -I -B {worker} rollback",
            python, "-I", "-B", str(worker), "switch-phase4a" if phase4a else "switch")


def inspect_recovery():
    print("\nCurrent recovery status (read-only):", flush=True)
    for unit in (ORIGINAL, CANDIDATE, SUPERVISOR):
        print(unit, systemctl("show", "-p", "LoadState", "-p", "ActiveState",
                              "-p", "MainPID", "-p", "ControlPID", unit), flush=True)
    print("Runtime fence present:", os.path.lexists(FENCE), flush=True)
    print("Runtime drop-in present:", os.path.lexists(DROPIN), flush=True)
    require(not os.path.lexists(FENCE) and not os.path.lexists(DROPIN)
            and stopped(CANDIDATE), "Current recovery remains unconfirmed")
    pid = ready(ORIGINAL, ORIG_SRC, ORIG_PY, ORIG_CFG, ORIG_SOCK, 8)
    check_moonraker(pid, 8)
    print("PASS: original Klippy is ready alone and Moonraker is connected.",
          flush=True)


class SessionReport:
    def __init__(self, path, terminal):
        self.log = path.open("a", buffering=1)
        self.terminal = terminal

    def write(self, text):
        self.log.write(text)
        if self.terminal is not None:
            try:
                self.terminal.write(text)
            except OSError:
                self.terminal = None

    def flush(self):
        self.log.flush()
        if self.terminal is not None:
            try:
                self.terminal.flush()
            except OSError:
                self.terminal = None



def main():
    mode = sys.argv[1]
    if mode == "inspect":
        inspect_recovery()
        return
    if mode == "observe":
        pid = ready(ORIGINAL, ORIG_SRC, ORIG_PY, ORIG_CFG, ORIG_SOCK, 8)
        observe_original(pid)
        print("Read-only observation finished. No services changed.", flush=True)
        return
    require(os.geteuid() == 0, "The supervisor requires root")
    if mode in {"development-session", "rollback-session"}:
        sys.stdout = sys.stderr = SessionReport(STATE / "report", sys.stdout)
    if mode == "submit-session":
        submit(sys.argv[2], sys.argv[3], development=True)
    elif mode == "development-session":
        # -I drops the script directory. Import only the recorded observer
        # bundle from the trusted, root-owned trial directory.
        sys.path.insert(0, str(STATE))
        switch(phase4a=True, development=True)
    elif mode == "submit":
        submit(sys.argv[2], sys.argv[3])
    elif mode == "submit-phase4a":
        submit(sys.argv[2], sys.argv[3], phase4a=True)
    elif mode == "switch":
        switch()
    elif mode == "switch-phase4a":
        switch(phase4a=True)
    elif mode in {"rollback", "rollback-session"}:
        # ExecStopPost is managed by PID 1 and runs after the worker cgroup stops.
        try:
            rollback()
        except Exception as error:
            print("ROLLBACK UNCONFIRMED:", safe_error(error), flush=True)
            result = "rollback-unconfirmed"
        else:
            success = os.environ.get("SERVICE_RESULT") == "success"
            if success and (STATE / "session-complete").exists():
                result = "session-complete"
            else:
                result = "pass" if success and (STATE / "measurement-pass").exists() else "trial-failed"
        if result not in {"pass", "session-complete"}:
            try:
                failure_evidence()
            except Exception as error:
                print("Startup evidence collection failed:", safe_error(error), flush=True)
        done = STATE / "result.tmp"
        done.write_text(result + "\n")
        done.chmod(0o644)
        print("FINAL:", result, flush=True)
        done.rename(STATE / "result")
        sys.exit(0 if result in {"pass", "session-complete"} else 1)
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
