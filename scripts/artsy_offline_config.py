"""Load the staged Klippy configuration inside a hardware-free container.

Invoke only with network and device isolation. Never run on the printer.
"""

import hashlib
import os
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
    require(os.statvfs("/").f_flag & os.ST_RDONLY, "Container root must be read-only")
    require({path.name for path in Path("/sys/class/net").iterdir()} == {"lo"},
            "Container network must contain only loopback")
    for path in ("/dev/serial", "/tmp/klipper_host_mcu", "/var/run/docker.sock"):
        require(not Path(path).exists(), "Host endpoint visible inside container")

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
    shaketune = probe.lookup_object("shaketune")
    cfg = probe.lookup_object("configfile").get_status(0)["settings"]
    require(shaketune._config.get_results_folder().resolve() == candidate / "ShakeTune_results",
            "ShakeTune effective result folder mismatch")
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
    require(probe.get_state_message()[1] == "startup", "Unexpected Klippy state")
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
        "Unexpected Klippy state", "Container root must be read-only",
        "Container network must contain only loopback", "Host endpoint visible inside container",
    }:
        print(error.args[0])
    for frame in traceback.extract_tb(error.__traceback__):
        print(f"  {Path(frame.filename).name}:{frame.lineno} {frame.name}")
    sys.exit(1)
