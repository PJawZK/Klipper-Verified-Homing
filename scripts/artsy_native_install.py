"""One-time reversible Artsy service cutover. No motion or heater commands."""

from configparser import RawConfigParser
import difflib
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

if __package__:
    from . import artsy_stationary_trial as checks
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import artsy_stationary_trial as checks

ROOT = Path("/var/lib/kvh-artsy-native")
DROP = Path("/etc/systemd/system/klipper.service.d/90-kvh-native.conf")
BASE_UNIT = Path("/etc/systemd/system/klipper.service")
ORIGINAL = checks.ORIGINAL
CONFIG = checks.ORIG_CFG
LOG = checks.ORIG_LOG
SOCKET = checks.ORIG_SOCK
RECEIPT = ROOT / "transaction"
UNIT = "kvh-artsy-native-cutover"
SUPERVISOR_MASK = BASE_UNIT.with_name(checks.SUPERVISOR)
PATCHES = ("artsy-phase4a-legacy.patch", "native-verified-homing-legacy.patch")
MODULES = {
    "extra.py": "klippy/extras/verified_homing.py",
    "kvh_pair_engine.py": "klippy/kvh_pair_engine.py",
    "verified_homing.py": "klippy/verified_homing.py",
}
MANIFEST = (
    "artsy_native_install.py", "artsy_stationary_trial.py", "artsy-phase4a-legacy.patch",
    "native-verified-homing-legacy.patch", "extra.py", "kvh_pair_engine.py", "verified_homing.py",
)

G28_PATCHES = ("native-g28-legacy.patch", "native-motion-speeds-legacy.patch",
               "artsy-verified-g28-legacy.patch")
REACHABILITY = "verified_homing_reachability.py"
G28_MODULES = {**MODULES, REACHABILITY: "klippy/extras/" + REACHABILITY}
G28_MANIFEST = MANIFEST + G28_PATCHES + (REACHABILITY,)

IDLE_PATCH = "native-rejected-idle-legacy.patch"
IDLE_MANIFEST = MANIFEST + (IDLE_PATCH, REACHABILITY)
TOOLHEAD = "klippy/toolhead.py"
IDLE_TOOLHEAD = "8bee4ef773220b27f7451243da1e4b33f920989220405961e5267a04a5a2ebbe"

OPTIONS = {
    "enabled": "true", "x_extension": "19", "x_tolerance": "1",
    "y_extension": "5", "y_tolerance": "1", "homing_current": "0.7",
}
require = checks.require


def edit_config(text):
    """Preserve comments, includes and the existing Klipper autosave tail."""
    marker = "#*# <---------------------- SAVE_CONFIG ---------------------->"
    original, separator, autosave = text.partition(marker)
    parser = RawConfigParser(inline_comment_prefixes=(";", "#"), strict=True)
    parser.read_string(original)
    require(not parser.has_section("verified_homing")
            and not re.search(r"(?im)^#\*#\s*\[verified_homing\]", autosave),
            "An existing Verified Homing section requires review")
    for section, option, expected in (("extruder", "nozzle_diameter", 0.6),
                                      ("stepper_z", "position_max", 235.1)):
        require(parser.getfloat(section, option) == expected,
                f"Active main {section}.{option} differs from {expected:g}")
    require(parser.getfloat("stepper_x", "position_max") in (237., 249.5),
            "Active X maximum is outside the reviewed values")
    section = None
    changed = False
    lines = []
    for line in original.splitlines(keepends=True):
        header = re.match(r"^\s*\[([^]]+)\]", line)
        if header:
            section = header[1]
        if section == "stepper_x":
            line, count = re.subn(
                r"(?i)^(\s*position_max\s*[:=]\s*)(?:249\.5|237(?:\.0+)?)(?=\s*(?:[#;]|$))",
                r"\g<1>237.0", line)
            if count:
                require(not changed, "Duplicate X maximum")
                changed = True
        lines.append(line)
    require(changed, "Could not safely edit the main X maximum")
    options = "".join(f"{key}: {value}\n" for key, value in OPTIONS.items())
    return "".join(lines).rstrip() + "\n\n[verified_homing]\n" + options + "\n" + separator + autosave


def atomic(path, data, mode, owner=None):
    if path == CONFIG:
        require(path.resolve(strict=True) == path and path.is_file(), "Active printer.cfg is redirected")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        temporary = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            os.fchmod(out.fileno(), mode)
            if owner is not None:
                os.fchown(out.fileno(), *owner)
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace_config(data):
    info = CONFIG.stat()
    atomic(CONFIG, data, stat.S_IMODE(info.st_mode), (info.st_uid, info.st_gid))


def action(*args, deadline=25, operation=None, **options):
    label = operation or Path(args[0]).name
    print(f"Preflight: {label} (deadline {deadline}s)", flush=True)
    try:
        return subprocess.run(args, timeout=deadline, check=True, **options)
    except subprocess.TimeoutExpired as error:
        raise checks.TrialError(f"{label} timed out after {deadline}s") from error
    except subprocess.CalledProcessError as error:
        raise checks.TrialError(f"{label} failed (exit {error.returncode})") from error


def as_owner(*args, deadline=60, operation=None, **options):
    return action("/usr/sbin/runuser", "-u", "biqu", "--", *map(str, args),
                  deadline=deadline, operation=operation or Path(args[0]).name, **options)


def baseline():
    require(not checks.FENCE.exists() and not checks.DROPIN.exists()
            and checks.stopped(checks.CANDIDATE) and checks.stopped(checks.SUPERVISOR),
            "An experimental session or fence is active")
    pid = checks.ready(ORIGINAL, checks.ORIG_SRC, checks.ORIG_PY, CONFIG, SOCKET, 6)
    require(checks.property_of(ORIGINAL, "FragmentPath") == str(BASE_UNIT)
            and checks.property_of(ORIGINAL, "User") == "biqu"
            and not checks.property_of(ORIGINAL, "DropInPaths")
            and not os.path.lexists(DROP), "Original service differs from reviewed launch")
    expected = [checks.ORIG_PY, checks.ORIG_SRC / "klippy/klippy.py", CONFIG,
                "-I", SOCKET.with_name("klippy.serial"), "-l", LOG, "-a", SOCKET]
    actual = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
    require(actual == [str(part).encode() for part in expected] + [b""],
            "Original command line differs from reviewed launch")
    checks.check_moonraker(pid, 6)
    return pid


def native_status(objects):
    return checks.rpc(SOCKET, "objects/query", {"objects": objects}, timeout=4)["status"]


def parsed_config(source, contents, *, proposed=False):
    # Exercise the native parser as biqu, with no reactor, MCU or config loading.
    code = """
import json, sys
from types import SimpleNamespace
sys.path.insert(0, sys.argv[1])
import configfile
filename = sys.argv[2]
body = sys.stdin.read()
gcode = SimpleNamespace(register_command=lambda *a, **k: None)
printer = SimpleNamespace(lookup_object=lambda name: gcode,
                          get_start_args=lambda: {"config_file": filename})
reader = configfile.PrinterConfig(printer)
read = reader._read_config_file
reader._read_config_file = lambda name: body if name == filename else read(name)
parsed = reader.read_main_config()
reader._build_status(parsed)
print(json.dumps(reader.get_status(0)["config"]))
"""
    proc = as_owner(checks.NEW_PY, "-I", "-B", "-c", code, source / "klippy", CONFIG,
                    input=contents, capture_output=True, deadline=35,
                    operation="parse proposed config" if proposed else "parse current config")
    return json.loads(proc.stdout)


def shaketune_runtime_macros(running, template):
    options = running.get("shaketune", {})
    if options.get("show_macros_in_webui", "true").lower() in {"false", "no", "off", "0"}:
        return {}
    # stage() verifies the Shake&Tune link and this template's manifest hash.
    parser = RawConfigParser()
    parser.read_string(template.read_text())
    macros = {}
    for section in parser.sections():
        name = section.lower()
        macro = running.get(name, {})
        require(name.startswith("gcode_macro ") and set(macro) == {"gcode", "description"}
                and macro["gcode"] == parser.get(section, "gcode"),
                f"Unexpected Shake&Tune runtime macro [{name}]")
        # Shake&Tune replaces the template description at load time. Preserve
        # the running description as part of the post-cutover equality check.
        macros[name] = macro
    require(bool(macros), "Shake&Tune runtime macro template is empty")
    return macros


def with_runtime_macros(config, macros):
    require(not config.keys() & macros.keys(), "Shake&Tune runtime macro collides with disk config")
    return {**config, **macros}


def compare_live_config(on_disk, running):
    # Allow only the owner-confirmed edits being reconciled at this cutover.
    for section, key, allowed in (("stepper_x", "position_max", {249.5, 237.}),
                                  ("stepper_z", "position_max", {235.1}),
                                  ("extruder", "nozzle_diameter", {0.4, 0.6})):
        left, right = on_disk[section], running[section]
        require(float(left[key]) in allowed and float(right[key]) in allowed,
                f"Unreviewed value for {section}.{key}")
        left[key] = right[key]
    require(on_disk == running, "Active include graph/config differs from running Klipper")


def native_current_targets(settings, development):
    source, python = ((checks.NEW_SRC, checks.NEW_PY) if development
                      else (checks.ORIG_SRC, checks.ORIG_PY))
    params = {name: {key: settings[name][key] for key in
                     ("run_current", "hold_current", "sense_resistor")}
              for name in checks.DRIVERS}
    code = """
import json, sys
sys.path.insert(0, sys.argv[1])
from extras.tmc2130 import TMCCurrentHelper
result = {}
for name, values in json.loads(sys.argv[2]).items():
    helper = TMCCurrentHelper.__new__(TMCCurrentHelper)
    helper.sense_resistor = values["sense_resistor"]
    vsense, run, hold = helper._calc_current(values["run_current"], values["hold_current"])
    result[name] = [helper._calc_current_from_bits(bits, vsense) for bits in (run, hold)]
print(json.dumps(result))
"""
    proc = as_owner(python, "-I", "-B", "-c", code, source / "klippy", json.dumps(params),
                    deadline=5, capture_output=True, operation="calculate expected native XY currents")
    return json.loads(proc.stdout)


def idle_state(*, fresh=False, development=False, native_source=False):
    cached = {}

    def current_targets(settings):
        key = json.dumps({name: settings[name] for name in checks.DRIVERS}, sort_keys=True)
        if key not in cached:
            cached[key] = native_current_targets(settings, development or native_source)
        return cached[key]

    telemetry = checks.settled_snapshot(
        SOCKET, candidate=development, historical_ebb=not fresh, historical_primary=not fresh,
        fresh_rollback=fresh and not development, fresh_observer=fresh and development,
        expected_currents=current_targets)
    status = native_status({"configfile": ["config", "settings"], "virtual_sdcard": ["file_path"]})
    config = status["configfile"]["config"]
    settings = status["configfile"]["settings"]
    require(not status["virtual_sdcard"].get("file_path"), "A virtual SD file is still selected")
    require(not any(name.lower().startswith("delayed_gcode ")
                    and float(options.get("initial_duration", 0)) > 0
                    for name, options in config.items()), "An automatic startup macro requires review")
    return config, settings, telemetry["identity"]


def digest(path):
    if not os.path.lexists(path):
        return None
    require(path.is_file() and not path.is_symlink() and path.parent.resolve() == path.parent,
            f"Unsafe staged file: {path.name}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def apply_patch(source, patch, *, reverse=False, owner=True, paths=()):
    label = ("reverse " if reverse else "apply ") + patch.name
    args = ["/usr/bin/git", "-C", source, "apply"]
    if reverse:
        args.append("--reverse")
    args.extend(f"--include={path}" for path in paths)
    run = as_owner if owner else action
    run(*args, "--check", patch, deadline=12, operation=f"check {label}")
    run(*args, patch, deadline=12, operation=label)


def stage(job):
    source = checks.NEW_SRC
    require(as_owner("/usr/bin/git", "-C", source, "rev-parse", "HEAD",
                     capture_output=True, deadline=12, operation="verify staged revision"
                     ).stdout.decode().strip() == checks.REVISION, "Staged source revision differs")
    print("Preflight: verify staged tracked code and add-on fingerprints", flush=True)
    require(not checks.candidate_tracked_changes(), "Staged tracked files differ")
    for name, expected in checks.INPUTS.items():
        if name.startswith(("addons/", "klipper/")):
            path = checks.STAGED / name
            require(path.is_file() and digest(path.resolve()) == expected,
                    f"Reviewed staged add-on differs: {name}")
    require((source / "klippy/extras/shaketune").resolve() == checks.STAGED / "addons/shaketune",
            "Staged ShakeTune link differs")
    require(checks.NEW_PY.is_file() and os.access(checks.NEW_PY, os.X_OK),
            "Staged Python environment is missing")
    helper = source / "klippy/chelper/c_helper.so"
    helper_hash = digest(helper)
    require(helper_hash is not None, "Staged compiled helper is missing")
    helper_mtime = helper.stat().st_mtime_ns
    require(all(path.stat().st_mtime_ns <= helper_mtime
                for path in helper.parent.iterdir()
                if path.suffix in {".c", ".h"} or path.name == "__init__.py"),
            "Staged compiled helper is older than its inputs; startup would rebuild it")
    require(all(digest(source / path) is None for path in MODULES.values()),
            "Staged native module path already exists")
    # Predict each patch state using only the five touched files. Record every
    # state before writing to the live tree, including interrupted installs.
    paths = sorted(checks.PHASE4A_CORE)
    states = [{path: digest(source / path) for path in paths}]
    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory)
        for path in paths:
            (scratch / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / path, scratch / path)
        for name in PATCHES:
            apply_patch(scratch, job / name, owner=False)
            states.append({path: digest(scratch / path) for path in paths})
    require(states[1] == checks.PHASE4A_CORE, "Phase 4A patch result differs from the reviewed hashes")
    modules = {path: digest(job / name) for name, path in MODULES.items()}
    atomic(job / "source-hashes.json", json.dumps({
        "states": states, "modules": modules, "helper": helper_hash, "helper_mtime": helper_mtime,
        "patches": {name: digest(job / name) for name in PATCHES},
    }).encode(), 0o600)
    for name, expected in zip(PATCHES, states[1:]):
        apply_patch(source, job / name)
        require(all(digest(source / path) == value for path, value in expected.items()),
                f"Staged files differ after {name}")
    owner = pwd.getpwnam("biqu")
    for name, path in MODULES.items():
        # Rename an entirely written module into place, so interruption leaves
        # either the recorded bytes or an absent module.
        atomic(source / path, (job / name).read_bytes(), 0o644, (owner.pw_uid, owner.pw_gid))
        require(digest(source / path) == modules[path], f"Staged module differs: {path}")
    require(digest(helper) == helper_hash and helper.stat().st_mtime_ns == helper_mtime,
            "Staged compiled helper changed")
    return source


def restore_stage(job):
    receipt = job / "source-hashes.json"
    if not receipt.exists():
        return
    record = json.loads(receipt.read_text())
    source = checks.NEW_SRC
    states = record["states"]
    observed = {path: digest(source / path) for path in states[0]}
    require(all(any(state[path] == value for state in states) for path, value in observed.items()),
            "Staged patch hashes differ; reversal requires review")
    for name in PATCHES:
        require(digest(job / name) == record["patches"][name], f"Rollback patch differs: {name}")
    for path, expected in record["modules"].items():
        require(digest(source / path) in (None, expected),
                f"Staged module differs; reversal requires review: {path}")
    for path in record["modules"]:
        (source / path).unlink(missing_ok=True)
    for index in range(len(PATCHES), 0, -1):
        # A killed git apply may have written only some of its files.
        paths = [path for path, value in observed.items()
                 if value == states[index][path] and value != states[index - 1][path]]
        if paths:
            apply_patch(source, job / PATCHES[index - 1], reverse=True, paths=paths)
            for path in paths:
                observed[path] = digest(source / path)
                require(observed[path] == states[index - 1][path],
                        f"Staged file differs after reversal: {path}")
    require(observed == states[0], "Staged files did not return to the reviewed base")
    print("PASS: staged patch and module files restored to recorded hashes", flush=True)


def sd_path(settings):
    path = settings["virtual_sdcard"]["path"]
    return (checks.HOME / path[2:] if path.startswith("~/") else Path(path)).resolve()


def verify_frontend(pid, settings, *, restart=False, updating=False):
    from urllib.parse import quote

    checks.check_moonraker(pid, 25)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def http(route, body=None, limit=None):
        headers = {} if body is None else {"Content-Type": "application/json"}
        request = urllib.request.Request("http://127.0.0.1:7125" + route, body, headers)
        with opener.open(request, timeout=6) as response:
            return response.read() if limit is None else response.read(limit)

    roots = {item["name"]: item for item in json.loads(http("/server/files/roots"))["result"]}
    for name, path in (("config", CONFIG.parent), ("gcodes", sd_path(settings))):
        root = roots[name]
        require(Path(root["path"]).resolve() == path.resolve() and root["permissions"] == "rw",
                f"Moonraker {name} root differs or is read-only")
    require(http("/server/files/config/" + quote(CONFIG.name)) == CONFIG.read_bytes(),
            "Moonraker serves a different printer.cfg")
    require(bool(http("/server/files/klippy.log", limit=1)), "Moonraker Klipper log is unavailable")
    checks.command("/usr/bin/test", "-w", str(CONFIG), as_user=True)
    checks.command("/usr/bin/test", "-w", str(CONFIG.parent), as_user=True)
    data = json.loads(http("/printer/objects/query?verified_homing"))["result"]["status"]["verified_homing"]
    require(data["enabled"] and data["state"] == "configured", "Native status unavailable")
    saved = {}
    if updating:
        saved["g28"] = {key: data.get(key) for key in ("g28_mode", "g28_axes")}
    for axis in "xy":
        status = data["axes"][axis]
        require(status["staged_reference"] is None, "Unsaved reference pending")
        if updating:
            require(status["learned_reference_span"] is not None, "Missing saved reference")
            saved[axis] = {key: status[key] for key in (
                "learned_reference_span", "saved_repeatability", "minimum", "maximum", "endstop")}
        else:
            require(status["learned_reference_span"] is None, "Native calibration already seeded")
    submitted = time.time()
    http("/printer/gcode/script", json.dumps({"script": "VERIFIED_HOMING_STATUS"}).encode())
    store = json.loads(http("/server/gcode_store?count=20"))["result"]["gcode_store"]
    require(any(item["time"] >= submitted and '"learned_reference_span":' in item["message"]
                for item in store),
            "Native status response missing from Moonraker console history")
    print("PASS: normal socket, Moonraker console/status, active config, writable roots and Klipper log", flush=True)
    if restart:
        since = time.time()
        http("/printer/restart", b"{}")
        return since
    return saved


def start(src, python, *, native_update=False):
    since = time.time()
    checks.systemctl("start", ORIGINAL, deadline=20)
    return checks.ready(ORIGINAL, src, python, CONFIG, SOCKET, 45, log=LOG, since=since,
                        native_update=native_update)


def unload_supervisor():
    # A retained transient unit has higher systemd lookup priority than /etc.
    # Clear only stopped failure state and leave all prior reports in place.
    require(checks.stopped(checks.SUPERVISOR)
            and checks.property_of(checks.SUPERVISOR, "ControlPID") == "0",
            "Experimental supervisor still has work")
    if checks.property_of(checks.SUPERVISOR, "ActiveState") == "failed":
        try:
            checks.systemctl("reset-failed", checks.SUPERVISOR)
        except checks.TrialError:
            if checks.property_of(checks.SUPERVISOR, "LoadState") != "not-found":
                raise
    end = time.monotonic() + 5
    while checks.property_of(checks.SUPERVISOR, "LoadState") != "not-found":
        require(time.monotonic() < end, "Stopped experimental supervisor could not unload")
        time.sleep(0.25)


def install(job):
    require(not RECEIPT.exists(), "A native cutover already has a rollback receipt")
    pid = baseline()
    running, settings, identity = idle_state()
    require(sd_path(settings) == (CONFIG.parent.parent / "gcodes").resolve(),
            "Original G-code storage differs")
    require({"bdsensor", "shaketune"} <= set(settings), "Original add-ons missing")
    original = CONFIG.read_bytes()
    candidate = edit_config(original.decode()).encode()
    mode = CONFIG.stat()
    (job / "original.cfg").write_bytes(original)
    (job / "original-mode.json").write_text(json.dumps(
        [stat.S_IMODE(mode.st_mode), mode.st_uid, mode.st_gid]))
    (job / "original-unit.txt").write_text(checks.systemctl("cat", ORIGINAL))
    require(not os.path.lexists(SUPERVISOR_MASK), "Experimental supervisor unit path already exists")
    unload_supervisor()
    atomic(RECEIPT, job.name.encode(), 0o600)
    SUPERVISOR_MASK.symlink_to("/dev/null")
    checks.systemctl("daemon-reload")
    require(checks.property_of(checks.SUPERVISOR, "LoadState") == "masked",
            "Experimental supervisor mask not confirmed")
    require(baseline() == pid, "Original or experimental service changed before staging")
    source = stage(job)
    macros = shaketune_runtime_macros(
        running, source / "klippy/extras/shaketune/dummy_macros.cfg")
    compare_live_config(with_runtime_macros(parsed_config(source, original), macros), running)
    expected_config = with_runtime_macros(parsed_config(source, candidate, proposed=True), macros)
    require(expected_config["verified_homing"] == OPTIONS
            and float(expected_config["stepper_x"]["position_max"]) == 237.,
            "Native include graph overrides intended candidate settings")
    require(baseline() == pid and CONFIG.read_bytes() == original,
            "Original changed during offline staging")
    idle_state()
    DROP.parent.mkdir(mode=0o755, exist_ok=True)
    gate = job / "launch-ready"
    dropin = (f"[Unit]\nConditionPathExists={gate}\n[Service]\nWorkingDirectory={source}\n"
              + "ExecStart=\nExecStart="
              + " ".join(map(str, (checks.NEW_PY, source / "klippy/klippy.py", CONFIG,
                                   "-I", SOCKET.with_name("klippy.serial"), "-l", LOG, "-a", SOCKET)))
              + "\n")
    (job / "native-dropin.txt").write_text(dropin)
    atomic(job / "cutover-armed", b"yes\n", 0o600)
    print("Cutover armed: stopping original Klipper", flush=True)
    checks.systemctl("stop", ORIGINAL, deadline=20)
    require(checks.stopped(ORIGINAL) and not checks.klippy_processes(),
            "Original host stop is unconfirmed")
    require(CONFIG.read_bytes() == original and not os.path.lexists(DROP),
            "Active config or drop-in changed during cutover")
    atomic(DROP, dropin.encode(), 0o644)
    replace_config(candidate)
    atomic(gate, b"ready\n", 0o600)
    checks.systemctl("daemon-reload")
    pid = start(source, checks.NEW_PY, native_update=True)
    effective, observed, actual_identity = idle_state(fresh=True, development=True)
    require(effective == expected_config, "Effective native config differs from offline parsing")
    require(identity == actual_identity, "MCU identity differs from original")
    for section, key, value in (("stepper_x", "position_max", 237.),
                                ("stepper_z", "position_max", 235.1),
                                ("extruder", "nozzle_diameter", 0.6)):
        require(observed[section][key] == value, f"Effective {section}.{key} differs")
    require(observed["virtual_sdcard"]["path"] == settings["virtual_sdcard"]["path"],
            "Virtual SD setting changed")
    since = verify_frontend(pid, observed, restart=True)
    pid = checks.ready(ORIGINAL, source, checks.NEW_PY, CONFIG, SOCKET, 45, log=LOG, since=since,
                       native_update=True)
    effective, observed, actual_identity = idle_state(fresh=True, development=True)
    require(effective == expected_config and actual_identity == identity,
            "Config or MCU identity changed across the normal API restart")
    verify_frontend(pid, observed)
    print("PASS: native restart through Moonraker returned ready on the normal socket", flush=True)
    print("PASS: all four MCUs ready, idle, heaters off, no axes homed", flush=True)
    helper = source / "klippy/chelper/c_helper.so"
    recorded = json.loads((job / "source-hashes.json").read_text())
    require(digest(helper) == recorded["helper"]
            and helper.stat().st_mtime_ns == recorded["helper_mtime"],
            "Compiled helper changed during stationary startup")
    atomic(job / "installed", b"yes\n", 0o640)


def rollback(job, automatic=False):
    if not RECEIPT.exists():
        require(automatic, "There is no native cutover to roll back")
        return
    attempt = RECEIPT.read_text()
    require(re.fullmatch(r"[a-f0-9]{32}", attempt), "Invalid rollback receipt")
    original = ROOT / attempt
    if automatic and (original != job or (job / "installed").exists()):
        return
    if (original / "cutover-armed").exists():
        if not automatic and not checks.stopped(ORIGINAL):
            idle_state(native_source=True)
        if os.path.lexists(DROP):
            require(DROP.is_file() and not DROP.is_symlink()
                    and DROP.read_bytes() == (original / "native-dropin.txt").read_bytes(),
                    "Native service drop-in changed; rollback requires review")
        checks.systemctl("stop", ORIGINAL, deadline=20)
        require(checks.stopped(ORIGINAL) and not checks.klippy_processes(),
                "Candidate stop unconfirmed; original remains stopped")
        current = CONFIG.read_bytes()
        previous = (original / "original.cfg").read_bytes()
        if current != previous:
            (job / "config-before-rollback.cfg").write_bytes(current)
            # Keep later calibration/edits private and recoverable.
            mode, uid, gid = json.loads((original / "original-mode.json").read_text())
            atomic(CONFIG, previous, mode, (uid, gid))
        (original / "launch-ready").unlink(missing_ok=True)
        DROP.unlink(missing_ok=True)
        checks.systemctl("daemon-reload")
        require(CONFIG.read_bytes() == previous, "Restored config integrity differs")
        print("PASS: original service definition and configuration restored", flush=True)
        pid = start(checks.ORIG_SRC, checks.ORIG_PY)
        print("PASS: original Klipper process ready", flush=True)
        checks.check_moonraker(pid, 25)
        (original / "cutover-armed").unlink()
        print("PASS: original unit/config restored and Moonraker reconnected", flush=True)
    else:
        baseline()
        print("Original Klipper stayed active; restoring staged inputs only.", flush=True)
    restore_stage(original)
    if os.path.lexists(SUPERVISOR_MASK):
        require(SUPERVISOR_MASK.is_symlink() and os.readlink(SUPERVISOR_MASK) == "/dev/null",
                "Experimental supervisor mask changed; rollback requires review")
        SUPERVISOR_MASK.unlink()
    checks.systemctl("daemon-reload")
    RECEIPT.unlink()


HOMING = "klippy/extras/homing.py"
OLD_NATIVE = "770602279bd30297fe0fac05bfa9d6905eacdcde9f9d5f00dfecbf69e676f364"
ACTIVE_NATIVE = "75c5d6f1efcf429ce9f6befa479c680628fefba5e3797092182b7430f23aa530"
OVERRIDE = "klippy/extras/homing_override.py"
OVERRIDE_BASE = "22b2d6915fe96575e3bc38ba1dc2e8ab2c9773cf002607e097eca63e0074f15e"
G28_HASHES = {
    "klippy/toolhead.py": "b0cb137a1b04fa449af47bc8edf51154f94b62d20cf70f0691fc6e46fd3f8170",
    HOMING: "aa65411dc9a8c41ecd2423fe6c9128586772e4a90d854e04d52bb29439f1ebd2",
    OVERRIDE: "be51267933aa4a617d5af9862b7d373fa9ad5eabf38d35259f3d4ded2ad6c3e5",
}
NEW_HOMING = "a1c7e913dc8958aceaf105baf7a5090a2cc0dac063501ef7c3c583c552657c43"


def check_installed(original):
    source = checks.NEW_SRC
    record = json.loads((original / "source-hashes.json").read_text())
    extended = OVERRIDE in record["states"][1]
    expected_base = {**checks.PHASE4A_CORE, OVERRIDE: OVERRIDE_BASE} if extended else checks.PHASE4A_CORE
    modules = G28_MODULES if extended else MODULES
    require(record["states"][1] == expected_base
            and set(record["states"][2]) == set(expected_base)
            and set(record["modules"]) == set(modules.values()), "Unexpected staged manifest")
    for path, expected in {**record["states"][2], **record["modules"]}.items():
        require(expected and digest(source / path) == expected, f"Installed file differs: {path}")
    for name in PATCHES:
        require(digest(original / name) == record["patches"][name], "Rollback patch differs")
    helper = source / "klippy/chelper/c_helper.so"
    require(digest(helper) == record["helper"] and helper.stat().st_mtime_ns == record["helper_mtime"],
            "Compiled helper differs")
    return record


def update_files(original):
    # Bundle names are distinct even though two installed paths share a basename.
    files = {name: checks.NEW_SRC / path for name, path in MODULES.items()}
    files.update({"new-homing": checks.NEW_SRC / HOMING, PATCHES[1]: original / PATCHES[1],
                  "new-receipt": original / "source-hashes.json"})
    return files


def g28_update_files(original):
    files = {name: checks.NEW_SRC / path for name, path in G28_MODULES.items()}
    files.update({f"new-{Path(path).name}": checks.NEW_SRC / path for path in G28_HASHES})
    files.update({"new-rollback-patch": original / PATCHES[1],
                  "new-receipt": original / "source-hashes.json"})
    return files


def prepare_combined_patch(scratch, job, record, final):
    combined = job / "new-rollback-patch"
    patch_lines = []
    for path, expected in record["states"][1].items():
        require(digest(scratch / path) == expected, f"Native baseline reversal differs: {path}")
        patch_lines.extend(difflib.diff_bytes(
            difflib.unified_diff, (scratch / path).read_bytes().splitlines(keepends=True),
            final[path].splitlines(keepends=True), ("a/" + path).encode(), ("b/" + path).encode()))
    atomic(combined, b"".join(patch_lines), 0o600)
    apply_patch(scratch, combined, owner=False)
    require(all(digest(scratch / path) == expected for path, expected in record["states"][2].items()),
            "Combined native rollback patch does not reproduce the reviewed source")
    apply_patch(scratch, combined, owner=False, reverse=True)
    require(all(digest(scratch / path) == expected for path, expected in record["states"][1].items()),
            "Combined native reverse patch does not restore the reviewed source")
    record["patches"][PATCHES[1]] = digest(combined)


def prepare_g28_update(job, original, record):
    source = checks.NEW_SRC
    require(record["patches"][PATCHES[1]] == ACTIVE_NATIVE
            and record["states"][2][HOMING] == NEW_HOMING
            and digest(source / OVERRIDE) == OVERRIDE_BASE
            and digest(source / G28_MODULES[REACHABILITY]) is None,
            "Expected the accepted stationary reliability installation")
    for state in record["states"]:
        state[OVERRIDE] = OVERRIDE_BASE
    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory)
        for path in record["states"][2]:
            target = scratch / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / path, target)
        for name in G28_PATCHES:
            apply_patch(scratch, job / name, owner=False)
        for path, expected in G28_HASHES.items():
            require(digest(scratch / path) == expected, f"G28 patch result differs: {path}")
            atomic(job / f"new-{Path(path).name}", (scratch / path).read_bytes(), 0o600)
        # Reconstruct the verified Phase 4A state, then derive one complete
        # reverse patch for the original receipt's two-stage rollback.
        final = {path: (scratch / path).read_bytes() for path in record["states"][2]}
        for name in reversed(G28_PATCHES):
            apply_patch(scratch, job / name, owner=False, reverse=True)
        apply_patch(scratch, original / PATCHES[1], owner=False, reverse=True)
        record["states"][2].update(G28_HASHES)
        prepare_combined_patch(scratch, job, record, final)
    for name, path in G28_MODULES.items():
        compile((job / name).read_bytes(), path, "exec")
        record["modules"][path] = digest(job / name)
    atomic(job / "new-receipt", json.dumps(record).encode(), 0o600)
    for name, path in g28_update_files(original).items():
        if name != REACHABILITY:
            atomic(job / ("old-" + name), path.read_bytes(), 0o600)
    check_installed(original)


def idle_update_files(original):
    return {"new-toolhead.py": checks.NEW_SRC / TOOLHEAD,
            "new-rollback-patch": original / PATCHES[1],
            "new-receipt": original / "source-hashes.json"}


def prepare_idle_update(job, original, record):
    require(all(record["states"][2].get(path) == expected
                for path, expected in G28_HASHES.items())
            and record["modules"] == {path: digest(job / name) for name, path in G28_MODULES.items()},
            "Expected the accepted generic G28 installation at 4e102f3")
    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory)
        for path in record["states"][2]:
            target = scratch / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(checks.NEW_SRC / path, target)
        fix = job / IDLE_PATCH
        apply_patch(scratch, fix, owner=False)
        require(digest(scratch / TOOLHEAD) == IDLE_TOOLHEAD, "Idle patch result differs")
        final = {path: (scratch / path).read_bytes() for path in record["states"][2]}
        atomic(job / "new-toolhead.py", final[TOOLHEAD], 0o600)
        apply_patch(scratch, fix, owner=False, reverse=True)
        require(digest(scratch / TOOLHEAD) == G28_HASHES[TOOLHEAD], "Idle patch reversal differs")
        apply_patch(scratch, original / PATCHES[1], owner=False, reverse=True)
        record["states"][2][TOOLHEAD] = IDLE_TOOLHEAD
        prepare_combined_patch(scratch, job, record, final)
    atomic(job / "new-receipt", json.dumps(record).encode(), 0o600)
    for name, path in idle_update_files(original).items():
        atomic(job / ("old-" + name), path.read_bytes(), 0o600)
    check_installed(original)


def prepare_update(job, original):
    record = check_installed(original)
    if (job / IDLE_PATCH).exists():
        prepare_idle_update(job, original, record)
        return
    if (job / REACHABILITY).exists():
        prepare_g28_update(job, original, record)
        return
    patch = original / PATCHES[1]
    replacement = job / patch.name
    require(record["patches"][patch.name] == OLD_NATIVE
            and record["states"][2][HOMING] == checks.PHASE4A_CORE[HOMING]
            and replacement.read_bytes().startswith(patch.read_bytes()), "Unexpected native baseline")
    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory)
        target = scratch / HOMING
        target.parent.mkdir(parents=True)
        shutil.copyfile(checks.NEW_SRC / HOMING, target)
        apply_patch(scratch, replacement, owner=False, paths=[HOMING])
        require(digest(target) == NEW_HOMING, "Unexpected homing patch result")
        atomic(job / "new-homing", target.read_bytes(), 0o600)
        apply_patch(scratch, replacement, owner=False, reverse=True, paths=[HOMING])
        require(digest(target) == checks.PHASE4A_CORE[HOMING], "Homing reversal differs")
    record["states"][2][HOMING] = NEW_HOMING
    record["patches"][patch.name] = digest(replacement)
    for name, path in MODULES.items():
        require(digest(job / name), "Missing module payload")
        compile((job / name).read_bytes(), path, "exec")
        record["modules"][path] = digest(job / name)
    atomic(job / "new-receipt", json.dumps(record).encode(), 0o600)
    for name, path in update_files(original).items():
        atomic(job / ("old-" + name), path.read_bytes(), 0o600)
    check_installed(original)


def stop_native(original):
    checks.systemctl("stop", ORIGINAL, deadline=20)
    require(checks.stopped(ORIGINAL) and not checks.klippy_processes(), "Native stop unconfirmed")
    (original / "launch-ready").unlink(missing_ok=True)


def replace_update(job, original, reverse=False):
    if (job / IDLE_PATCH).exists():
        files = idle_update_files(original)
    elif (job / REACHABILITY).exists():
        files = g28_update_files(original)
    else:
        files = update_files(original)
    for new, path in files.items():
        old = job / ("old-" + new)
        replacement = job / new
        allowed = (digest(old), digest(replacement)) if reverse else (digest(old),)
        require(digest(path) in allowed, f"Unexpected update state: {path.name}")
        if new == REACHABILITY:
            if reverse:
                path.unlink(missing_ok=True)
            else:
                owner = (checks.NEW_SRC / "klippy/extras/verified_homing.py").stat()
                atomic(path, replacement.read_bytes(), 0o644, (owner.st_uid, owner.st_gid))
        else:
            info = path.stat()
            atomic(path, (old if reverse else replacement).read_bytes(), stat.S_IMODE(info.st_mode),
                   (info.st_uid, info.st_gid))
    check_installed(original)


def update_native(job, recover=False):
    marker = job / "update-armed"
    if recover and not marker.exists():
        return
    attempt = RECEIPT.read_text()
    require(re.fullmatch(r"[a-f0-9]{32}", attempt), "Invalid installation receipt")
    original = ROOT / attempt
    require((original / "installed").is_file() and (original / "cutover-armed").is_file()
            and DROP.read_bytes() == (original / "native-dropin.txt").read_bytes()
            and SUPERVISOR_MASK.is_symlink() and os.readlink(SUPERVISOR_MASK) == "/dev/null",
            "Native installation or supervisor fence differs")
    gate = original / "launch-ready"
    if recover:
        require(marker.read_text() == attempt, "Installation changed during update")
        if not checks.stopped(ORIGINAL) and (job / "starting").exists():
            idle_state(fresh=True, development=True)
    else:
        require(gate.is_file(), "Missing launch gate")
        pid = checks.ready(ORIGINAL, checks.NEW_SRC, checks.NEW_PY, CONFIG, SOCKET, 10)
        before, settings, identity = idle_state(development=True)
        saved = verify_frontend(pid, settings, updating=True)
        config_hash = digest(CONFIG)
        prepare_update(job, original)
        require(idle_state(development=True) == (before, settings, identity)
                and digest(CONFIG) == config_hash, "Native state or printer.cfg changed")
        atomic(job / "pre-update-state.json",
               json.dumps([before, settings, identity, saved, config_hash]).encode(), 0o600)
        atomic(marker, attempt.encode(), 0o600)
    before, before_settings, identity, saved, config_hash = json.loads(
        (job / "pre-update-state.json").read_text())
    stop_native(original)
    replace_update(job, original, reverse=recover)
    if recover:
        print("PASS: prior source, reverse patches and receipt restored and verified", flush=True)
    atomic(job / "starting", b"yes", 0o600)
    atomic(gate, b"ready\n", 0o600)
    pid = start(checks.NEW_SRC, checks.NEW_PY, native_update=True)
    config, settings, actual = idle_state(fresh=True, development=True)
    require(config == before and settings == before_settings and actual == identity,
            "Native configuration, parsed settings or MCU identity changed")
    if recover:
        print("PASS: restored native service is stationary and ready", flush=True)
    observed = verify_frontend(pid, settings, updating=True)
    require(observed == saved and digest(CONFIG) == config_hash, "Saved calibration or config changed")
    print("PASS: saved references, repeatability, limits, G28 policy and printer.cfg unchanged", flush=True)
    check_installed(original)
    print("PASS: prior native installation restored" if recover else
          "PASS: native reliability update applied, rollback hashes verified, stationary and ready", flush=True)


def submit(mode, attempt, payload):
    require(mode in ("install", "rollback", "update") and re.fullmatch(r"[a-f0-9]{32}", attempt),
            "Invalid action or attempt")
    account = pwd.getpwnam("biqu")
    ROOT.mkdir(mode=0o750, exist_ok=True)
    require(ROOT.resolve() == ROOT and ROOT.stat().st_uid == 0, "Invalid native state directory")
    os.chown(ROOT, 0, account.pw_gid)
    ROOT.chmod(0o750)
    job = ROOT / attempt
    job.mkdir(mode=0o750)
    os.chown(job, 0, account.pw_gid)
    job.chmod(0o750)
    manifests = (IDLE_MANIFEST, G28_MANIFEST) if mode == "update" else (MANIFEST,)
    allowed_files = set().union(*manifests)
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r|*") as archive:
        seen = set()
        for member in archive:
            require(member.name in allowed_files and member.name not in seen and member.isfile()
                    and 0 < member.size <= 1024 * 1024, "Invalid installer bundle")
            seen.add(member.name)
            atomic(job / member.name, archive.extractfile(member).read(), 0o640, (0, account.pw_gid))
        require(any(seen == set(manifest) for manifest in manifests), "Installer bundle is incomplete")
    print("Submission: reviewed bundle stored", flush=True)
    worker = job / "artsy_native_install.py"
    command = f"/usr/bin/python3 -I -B {worker}"
    try:
        require(checks.stopped(UNIT + ".service"), "A native cutover worker is already running")
        if checks.property_of(UNIT + ".service", "ActiveState") == "failed":
            checks.systemctl("reset-failed", UNIT + ".service")
        action("/usr/bin/systemd-run", "--quiet", "--no-block", f"--unit={UNIT}",
               "--property=Type=exec", "--property=RuntimeMaxSec=260s", "--property=TimeoutStopSec=130s",
               f"--property=ExecStopPost={command} finalize {mode} {job}",
               "/usr/bin/python3", "-I", "-B", str(worker), "work", mode, str(job),
               operation="submit stationary cutover to systemd")
        print("Submission: systemd accepted cutover job", flush=True)
    except Exception as error:
        # A concurrent worker may already have the unit, but cannot own this job.
        atomic(job / "report", (f"STOP: {checks.safe_error(error)}\nFINAL: submit-failed\n").encode(),
               0o640, (0, account.pw_gid))
        atomic(job / "result", b"submit-failed\n", 0o640, (0, account.pw_gid))
        raise


def main():
    os.umask(0o077)
    require(os.geteuid() == 0, "Cutover worker requires the existing sudo authorization")
    phase, mode, path = sys.argv[1:]
    job = Path(path)
    require(job.parent == ROOT and mode in ("install", "rollback", "update")
            and phase in ("work", "finalize"), "Invalid cutover invocation")
    gid = pwd.getpwnam("biqu").pw_gid
    trial_lock = checks.STATE.with_name(f"{checks.STATE.name}.submit.lock")
    fd = os.open(trial_lock, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    with os.fdopen(fd, "r+") as trial, (ROOT / "lock").open("a") as lock, (
            job / "report").open("a", buffering=1) as report:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        metadata = os.fstat(trial.fileno())
        require(stat.S_ISREG(metadata.st_mode) and metadata.st_uid == 0
                and not metadata.st_mode & 0o077, "Unsafe experimental supervisor lock")
        os.fchown(report.fileno(), 0, gid)
        os.fchmod(report.fileno(), 0o640)
        sys.stdout = sys.stderr = report
        if phase == "work":
            try:
                fcntl.flock(trial, fcntl.LOCK_EX | fcntl.LOCK_NB)
                {"install": install, "rollback": rollback, "update": update_native}[mode](job)
            except Exception as error:
                print("STOP:", checks.safe_error(error), flush=True)
                if mode == "install" and RECEIPT.exists() and RECEIPT.read_text() == job.name:
                    milestone, _, issue = checks.startup_progress(checks.read_startup_tail(LOG))
                    print("Latest Klippy log milestone:", milestone, flush=True)
                    if issue:
                        print("Latest Klippy startup error:", issue, flush=True)
                raise SystemExit(1)
            return
        success = os.environ.get("SERVICE_RESULT") == "success"
        try:
            if mode == "install" and not success:
                if not RECEIPT.exists():
                    print("Preflight ended before service or config changes were armed.", flush=True)
                if RECEIPT.exists() and RECEIPT.read_text() == job.name:
                    fcntl.flock(trial, fcntl.LOCK_EX | fcntl.LOCK_NB)
                rollback(job, automatic=True)
            if mode == "update" and not success and (job / "update-armed").exists():
                fcntl.flock(trial, fcntl.LOCK_EX | fcntl.LOCK_NB)
                update_native(job, recover=True)
            result = {"install": "installed-stationary", "update": "updated-stationary",
                      "rollback": "rolled-back"}[mode] if success else "failed"
        except Exception as error:
            print("ROLLBACK UNCONFIRMED:", checks.safe_error(error), flush=True)
            result = "rollback-unconfirmed"
        print("FINAL:", result, flush=True)
        atomic(job / "result", (result + "\n").encode(), 0o640, (0, gid))


if __name__ == "__main__":
    main()
