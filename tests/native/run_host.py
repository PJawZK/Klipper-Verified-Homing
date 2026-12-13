import inspect
"""Run native Klippy against an MCU command file, with zero device transport."""

import argparse
from contextlib import ExitStack
import importlib.util
import logging
import shutil
from pathlib import Path
import sys
import tempfile
from unittest.mock import Mock, patch


def check_native_kvh(printer, enabled):
    gcode = printer.lookup_object("gcode")
    toolhead = printer.lookup_object("toolhead")
    webhooks = printer.lookup_object("webhooks")
    request = Mock()
    request.get_dict.return_value = {"verified_homing": None}
    webhooks.get_callback("objects/query")(request)
    status = request.send.call_args.args[0]["status"]["verified_homing"]
    assert status["enabled"] is enabled
    assert status["state"] == ("read_only" if enabled else "disabled")
    assert ("VERIFIED_HOMING_STATUS" in gcode.gcode_handlers) is enabled
    assert "VERIFIED_HOME" not in gcode.gcode_handlers
    if enabled:
        expected = {
            "x": {"minimum": -34., "maximum": 249.5, "working_span": 283.5,
                  "direction": "negative", "endstop": -34., "homing_speed": 75.},
            "y": {"minimum": 0., "maximum": 238.5, "working_span": 238.5,
                  "direction": "positive", "endstop": 238.5, "homing_speed": 75.},
        }
        for axis, geometry in expected.items():
            current = status["axes"][axis]
            assert {key: current[key] for key in geometry} == geometry
            assert current["learned_reference_span"] is None
            assert current["latest_measured_span"] is None
        start = toolhead.get_position()
        output = []
        gcode.register_output_handler(output.append)
        gcode.run_script_from_command("CHECK_KVH_MACRO")
        assert any('"state": "read_only"' in line for line in output)
        assert toolhead.get_position() == start
    else:
        assert not status["axes"]


def check_native_calibration(printer, toolhead, gcode, extra):
    from extras.verified_homing import load_config

    configfile = printer.lookup_object("configfile")
    now = printer.get_reactor().monotonic
    native_drip = toolhead.drip_move
    learn = "VERIFIED_HOMING_LEARN AXIS=Y CLEARANCE=1"
    stage = "VERIFIED_HOMING_STAGE_REFERENCE AXIS=Y"
    discard = "VERIFIED_HOMING_REJECT_REFERENCE AXIS=Y"
    measured = 241.
    suspect = False

    def drip(target, *args, **kwargs):
        ref = kwargs["homing_ref"]
        assert ref.axis == 1
        assert toolhead._homing_reference is ref
        assert "y" not in toolhead.get_status(now())["homed_axes"]
        if suspect:
            return native_drip(target, *args, **kwargs)
        point = toolhead.get_position(homing_ref=ref)
        point[1] += -(measured - 5.) if ref.released else 90.
        return native_drip(point, *args, **kwargs)

    def state():
        return extra.get_status(now())["axes"]["y"]

    def save_and_reload():
        with patch.object(gcode, "request_restart") as restart:
            gcode.run_script_from_command("SAVE_CONFIG")
        restart.assert_called_once_with("restart")
        parsed = configfile.read_main_config()
        cfg = parsed.getsection("verified_homing")
        for name in ("VERIFIED_HOME", "VERIFIED_HOMING_STATUS", "VERIFIED_HOMING_LEARN",
                     "VERIFIED_HOMING_STAGE_REFERENCE", "VERIFIED_HOMING_REJECT_REFERENCE"):
            gcode.register_command(name, None)
        printer.objects["verified_homing"] = load_config(cfg)
        # Clear only the pending-status bookkeeping the real restart resets.
        configfile.save_config_pending = False
        configfile.status_save_pending = {}
        return printer.lookup_object("verified_homing")

    def untouched(reference):
        assert state()["learned_reference_span"] == reference
        assert state()["staged_reference"] is None
        assert not configfile.get_status(now())["save_config_pending"]
        assert "y" not in toolhead.get_status(now())["homed_axes"]

    with patch.object(toolhead, "drip_move", side_effect=drip):
        assert state()["learned_reference_span"] is None
        expect_error(printer, "calibrated axis", lambda: gcode.run_script_from_command(
            "VERIFIED_HOME AXES=Y CLEARANCE=1"))
        suspect = True
        expect_error(printer, "complete pair", lambda: gcode.run_script_from_command(learn))
        untouched(None)
        assert state()["calibration"]["state"] == "sample_failed"
        assert not state()["calibration"]["spans"]
        expect_error(printer, "without a verification failure", lambda: gcode.run_script_from_command(stage))
        suspect = False
        gcode.run_script_from_command(learn)
        untouched(None)
        expect_error(printer, "proposal", lambda: gcode.run_script_from_command(stage))
        measured = 243.
        gcode.run_script_from_command(learn)
        assert state()["calibration"]["state"] == "review_failed"
        gcode.run_script_from_command(discard)
        assert state()["calibration"] is None
        measured = 241.25
        gcode.run_script_from_command(learn)
        measured = 241.5
        gcode.run_script_from_command(learn)
        review = state()["calibration"]
        assert review["spans"] == [241.25, 241.5]
        assert [review[k] for k in ("minimum", "maximum", "mean", "median", "variation",
                                    "proposed_reference")] == [241.25, 241.5, 241.375, 241.375, 0.25, 241.375]
        untouched(None)
        gcode.run_script_from_command(stage)
        assert state()["staged_reference"] == 241.375
        assert state()["learned_reference_span"] is None
        assert toolhead.get_status(now())["homed_axes"] == "x"
        extra = save_and_reload()
        assert state()["learned_reference_span"] == 241.375
        assert state()["saved_repeatability"]["spans"] == [241.25, 241.5]
        assert state()["calibration_compatibility"]["state"] == "compatible"
        assert state()["staged_reference"] is None
        rail = toolhead.get_kinematics().rails[1]
        with patch.object(rail, "get_range", return_value=(1., 238.5)):
            flags = state()["calibration_compatibility"]
            assert flags["working_range_changed"] and not flags["measurement_changed"]
        with patch.object(toolhead, "max_accel", toolhead.max_accel + 1):
            flags = state()["calibration_compatibility"]
            assert flags["measurement_changed"] and not flags["working_range_changed"]
        gcode.run_script_from_command("VERIFIED_HOME AXES=Y CLEARANCE=1")
        assert "y" in toolhead.get_status(now())["homed_axes"]
        assert not configfile.get_status(now())["save_config_pending"]
        measured = 242.75
        gcode.run_script_from_command(learn)
        measured = 243.
        gcode.run_script_from_command(learn)
        untouched(241.375)
        assert state()["calibration"]["proposed_reference"] == 242.875
        gcode.run_script_from_command(stage)
        assert state()["learned_reference_span"] == 241.375
        assert state()["staged_reference"] == 242.875
        extra = save_and_reload()
        assert state()["learned_reference_span"] == 242.875
        gcode.run_script_from_command("VERIFIED_HOME AXES=Y CLEARANCE=1")
        assert "y" in toolhead.get_status(now())["homed_axes"]


def check_native_verified_command(printer, calibration=False, artsy=False):
    # The fixture has received its only input. Avoid debug-file EOF while
    # native motor-enable and transport completions yield to the reactor.
    gcode_io = printer.lookup_object("gcode_io")
    printer.get_reactor().unregister_fd(gcode_io.fd_handle)
    toolhead = printer.lookup_object("toolhead")
    gcode = printer.lookup_object("gcode")
    gcode.is_fileinput = False
    extra = printer.lookup_object("verified_homing")
    sd = printer.lookup_object("virtual_sdcard")
    now = printer.get_reactor().monotonic
    if not artsy:
        gcode.run_script_from_command("G28 X Y\nG1 X100 Y100 F600")
    drivers = [printer.lookup_object("tmc2209 stepper_" + axis) for axis in "xy"]

    def current():
        return [(status["run_current"], status["hold_current"])
                for status in (driver.get_status() for driver in drivers)]

    with ExitStack() as stack:
        # File output has no register replies. Model acknowledgements and readback
        # while exercising the actual phase, capture, publication and cleanup code.
        for driver in drivers:
            stack.enter_context(patch.object(
                driver.mcu_tmc, "read_homing_register",
                side_effect=lambda name, deadline, d=driver: d.fields.registers[name]))
            stack.enter_context(patch.object(
                driver.mcu_tmc, "write_homing_register",
                side_effect=lambda name, value, deadline, mask=0:
                "readback_verified" if mask else "write_acknowledged"))
        if calibration:
            check_native_calibration(printer, toolhead, gcode, extra)
            gcode.run_script_from_command("M112")
            assert printer.is_shutdown()
            logging.info("KVH_NATIVE_PASS")
            printer.request_exit("exit")
            return
        if artsy:
            gcode.run_script_from_command("SET_TMC_CURRENT STEPPER=stepper_x CURRENT=1.05 HOLDCURRENT=0.55")
            gcode.run_script_from_command("SET_TMC_CURRENT STEPPER=stepper_y CURRENT=0.95 HOLDCURRENT=0.45")
        original_current = current()
        start = toolhead.get_position()
        expect_error(printer, "physical clearance",
                     lambda: gcode.run_script_from_command("VERIFIED_HOME AXES=Y"))
        expect_error(printer, "once",
                     lambda: gcode.run_script_from_command("VERIFIED_HOME AXES=YY CLEARANCE=1"))
        with patch.object(sd, "current_file", object()):
            expect_error(printer, "idle virtual SD",
                         lambda: gcode.run_script_from_command("VERIFIED_HOME AXES=Y CLEARANCE=1"))
        assert toolhead.get_position() == start
        assert not extra.admits_reference(object(), 1)
        expect_error(printer, "successful verification", lambda: gcode.run_script_from_command(
            "VERIFIED_HOMING_STAGE_REFERENCE AXIS=X"))
        native_drip = toolhead.drip_move
        captured = []
        reject = False
        offset = .25

        def drip(target, *args, **kwargs):
            from greenlet import greenlet

            if "homing_ref" not in kwargs:
                return native_drip(target, *args, **kwargs)
            assert all(run < 0.75 for run, _ in current())
            ref = kwargs["homing_ref"]
            info = ref.rail.get_homing_info()
            assert args[0] == (info.second_homing_speed if ref.released else info.speed)
            axis = ref.axis
            if not ref.released:
                def concurrent():
                    assert not extra.admits_reference(extra._active[1], axis)
                    expect_error(printer, "blocks motion", lambda: toolhead.move(start, 5.))
                    for command in ("M84", "TURN_OFF_HEATERS", "M106", "G1", "SDCARD_PRINT_FILE"):
                        expect_error(printer, "blocks motion",
                                     lambda: toolhead.check_homing_command(command))
                    toolhead.check_homing_command("M112")
                greenlet(concurrent).switch()
            assert "xy"[axis] not in toolhead.get_status(now())["homed_axes"]
            direction = 1 if target[axis] > toolhead.get_position(homing_ref=ref)[axis] else -1
            span = extra.calibration["xy"[axis]][0]
            distance = span - 5. + (-4. if reject else offset) if ref.released else 90.
            recorded = toolhead.get_position(homing_ref=ref)
            recorded[axis] += direction * distance
            captured.append(("xy"[axis], direction))
            return native_drip(recorded, *args, **kwargs)

        if not artsy:
            rail = toolhead.get_kinematics().rails[1]
            old = extra._conditions("y", rail)
            info = rail.get_homing_info()
            assert old["measurement"].get("second_speed", info.speed) == info.second_homing_speed
            with (patch.dict(extra.release_overrides, y=None),
                  patch.object(rail, "get_homing_info", return_value=info._replace(retract_dist=5.))):
                assert extra._conditions("y", rail) == old
            with patch.dict(extra.release_overrides, y=None):
                with patch.object(rail, "get_homing_info", return_value=info._replace(retract_dist=0.)):
                    expect_error(printer, "requires positive homing_retract_dist",
                                 lambda: gcode.run_script_from_command("VERIFIED_HOME AXES=Y CLEARANCE=1"))
            with patch.object(gcode, "is_fileinput", False), patch.object(toolhead, "drip_move", side_effect=drip):
                gcode.run_script_from_command("CHECK_KVH_MOTION_MACRO")
                expected = []
                for axis in "yx":
                    rail = toolhead.get_kinematics().rails["xy".index(axis)]
                    direction = 1 if rail.get_homing_info().positive_dir else -1
                    expected.extend([(axis, direction), (axis, -direction)])
                assert captured == expected
                assert toolhead.get_status(now())["homed_axes"] == "xy"
                status = extra.get_status(now())
                assert status["last"]["result"] == "accepted"
                assert status["axes"]["x"]["latest_measured_span"] == 288.25
                assert status["axes"]["x"]["learned_reference_span"] == 288.
                assert status["axes"]["y"]["latest_measured_span"] == 241.25
                assert status["axes"]["x"]["measured_minus_configured"] == 4.75
                output = []
                gcode.register_output_handler(output.append)
                gcode.run_script_from_command("VERIFIED_HOMING_STATUS")
                assert any("X travel vs configured 283.5 mm: learned +4.5 mm" in line for line in output)
                assert any("measured +4.75 mm" in line for line in output)
                assert toolhead._homing_reference is None
                assert current() == original_current
                gcode.run_script_from_command("G1 X100 Y100 F600")
                assert toolhead.get_position()[:2] == [100., 100.]
        if artsy:
            original = toolhead.get_position()
            with patch.object(toolhead, "drip_move", side_effect=drip):
                expect_error(printer, "confirmed clear start",
                             lambda: gcode.run_script_from_command("G28 X C1"))
                expect_error(printer, "confirmed clear start",
                             lambda: gcode.run_script_from_command("G28"))
                assert captured == [] and toolhead.get_position() == original
                assert not toolhead.get_status(now())["homed_axes"]
                with patch.object(sd, "current_file", object()):
                    expect_error(printer, "idle virtual SD",
                                 lambda: gcode.run_script_from_command("G28 C1"))
                provider = printer.lookup_object("verified_homing_reachability")
                with patch.object(provider, "_pose", return_value=(toolhead, "x", [-15., 0., 0., 0.])):
                    expect_error(printer, "confirmed clear start",
                                 lambda: gcode.run_script_from_command("G28 Y C1"))
                assert captured == []
                with patch.object(toolhead, "release_homing_reference",
                                  wraps=toolhead.release_homing_reference) as releases:
                    gcode.run_script_from_command("G28 C1")
                assert len(releases.call_args_list) == 4
                assert all(abs(call.args[1]) == 5. and call.kwargs["speed"] == 20.
                           for call in releases.call_args_list)
                assert [axis for axis, _ in captured] == ["y", "y", "x", "x"]
                assert toolhead.get_position()[:2] == [118.5, 118.5]
                assert toolhead.get_status(now())["homed_axes"] == "xyz"
                assert current() == original_current
            gcode.run_script_from_command("M112")
            assert printer.is_shutdown()
            logging.info("KVH_NATIVE_PASS")
            printer.request_exit("exit")
            return
        # Install only a fixture policy. Product code has no autonomous policy.
        from types import SimpleNamespace
        allowed = True
        decisions = []

        def allows_axis(index, command):
            decisions.append(index)
            return allowed

        extra.g28_mode = "policy"
        try:
            extra._check_g28_config()
        except printer.config_error as error:
            assert "policy is missing" in str(error)
        else:
            raise AssertionError("Missing G28 policy was accepted")
        printer.add_object("verified_homing_reachability", SimpleNamespace(allows_axis=allows_axis))
        extra._check_g28_config()
        with patch.object(toolhead, "drip_move", side_effect=drip):
            for command, axes in (("G28 Y", [1]), ("G28 X", [0]), ("G28 Y X", [0, 1])):
                decisions.clear()
                captured.clear()
                gcode.run_script_from_command(command)
                assert decisions == axes
                assert [axis for axis, _ in captured] == [
                    "xy"[axis] for axis in axes for _ in range(2)]
            allowed = False
            captured.clear()
            expect_error(printer, "clearance is unconfirmed",
                         lambda: gcode.run_script_from_command("G28 X"))
            assert captured == []
            with patch.object(sd, "current_file", object()):
                expect_error(printer, "idle virtual SD",
                             lambda: gcode.run_script_from_command("G28 Y"))
            # Unrestricted mode requires no policy decision.
            extra.g28_mode = "unrestricted"
            decisions.clear()
            captured.clear()
            gcode.run_script_from_command("G28")
            assert decisions == []
            extra.g28_mode = "policy"
            allowed = True
            assert [axis for axis, _ in captured] == ["x", "x", "y", "y"]
            assert toolhead.get_status(now())["homed_axes"] == "xyz"
        decisions.clear()
        gcode.run_script_from_command("G28 Z\nG1 Z10 F240\nPROBE")
        assert toolhead.get_status(now())["homed_axes"] == "xyz"
        assert decisions == []
        reject = True
        with patch.object(gcode, "is_fileinput", False), patch.object(toolhead, "drip_move", side_effect=drip):
            expect_error(printer, "does not match", lambda: gcode.run_script_from_command(
                "G28 Y"))
            assert toolhead.get_status(now())["homed_axes"] == "xz"
            status = extra.get_status(now())
            assert status["last"]["result"] == "failed"
            assert status["axes"]["x"]["latest_measured_span"] == 288.25
            assert status["axes"]["y"]["latest_measured_span"] == 237.
            assert not printer.is_shutdown()
            expect_error(printer, "blocks motion", lambda: gcode.run_script_from_command("G1 Y100"))
            expect_error(printer, "Retry the failed axis", lambda: gcode.run_script_from_command(
                "VERIFIED_HOME AXES=X CLEARANCE=1"))
            assert current() == original_current
            reject = False
            # A fresh comparison can pass while the measured contacts no
            # longer support the configured rail. Exercise both anchor signs.
            with patch.dict(extra.calibration, y=(238.5, 5., 1.)):
                offset = -.25
                expect_error(printer, "measured span", lambda: gcode.run_script_from_command(
                    "VERIFIED_HOME AXES=Y CLEARANCE=1"))
                assert toolhead.get_status(now())["homed_axes"] == "xz"
                assert extra.last["phase"] == "publication"
                assert current() == original_current
                expect_error(printer, "blocks motion", lambda: gcode.run_script_from_command("G1 Y100"))
                offset = 0.
                gcode.run_script_from_command("VERIFIED_HOME AXES=Y CLEARANCE=1")
                assert toolhead.get_status(now())["homed_axes"] == "xyz"
                assert extra.last["commanded_span"] == 238.5
            offset = .25
            gcode.run_script_from_command("VERIFIED_HOME AXES=Y CLEARANCE=1")
            assert toolhead.get_status(now())["homed_axes"] == "xyz"
            gcode.run_script_from_command("G1 X100 Y100 F600")
        # Reproduce the real idle transition with the rejected fence still set.
        reject = True
        with patch.object(toolhead, "drip_move", side_effect=drip):
            expect_error(printer, "does not match",
                         lambda: gcode.run_script_from_command("G28 Y"))
        idle = printer.lookup_object("idle_timeout")
        enabled = printer.lookup_object("stepper_enable")
        heaters = printer.lookup_object("heaters")
        motor_off_events = []
        printer.register_event_handler("stepper_enable:motor_off", motor_off_events.append)
        heater = Mock()
        with (patch.dict(heaters.heaters, fixture=heater),
              patch.object(gcode, "mutex", printer.get_reactor().mutex()),
              patch.object(toolhead, "check_busy", return_value=(0., idle.idle_timeout + 1., True))):
            idle.state = "Ready"
            assert idle.timeout_handler(now()) == printer.get_reactor().NEVER
        heater.set_temp.assert_called_once_with(0.)
        assert idle.state == "Idle"
        assert len(motor_off_events) == 1
        assert not any(enabled.get_status(now())["steppers"].values())
        assert toolhead.get_status(now())["homed_axes"] == ""
        assert toolhead._homing_reference_rejected
        for command in ("G1 X100", "G28 Z", "M104 S200", "SDCARD_PRINT_FILE FILENAME=test.gcode",
                        "SET_STEPPER_ENABLE STEPPER=stepper_x ENABLE=1"):
            expect_error(printer, "blocks motion", lambda: gcode.run_script_from_command(command))
        expect_error(printer, "blocks motion", lambda: toolhead.move(start, 5.))
        gcode.run_script_from_command("M105\nGET_POSITION\nVERIFIED_HOMING_STATUS\nM106 S128\nM107")
        reject = False
        with patch.object(toolhead, "drip_move", side_effect=drip):
            gcode.run_script_from_command("VERIFIED_HOME AXES=Y CLEARANCE=1")
        assert toolhead.get_status(now())["homed_axes"] == "y"
        assert not toolhead._homing_reference_rejected
        assert current() == original_current
        configfile = printer.lookup_object("configfile")
        assert not configfile.get_status(now())["save_config_pending"]
        gcode.run_script_from_command("VERIFIED_HOMING_STAGE_REFERENCE AXIS=X")
        pending = configfile.get_status(now())["save_config_pending_items"]
        assert pending["verified_homing"]["x_reference"] == "288.25"
        assert "x_calibration" in pending["verified_homing"]
        assert extra.get_status(now())["axes"]["x"]["learned_reference_span"] == 288.
        with patch.object(gcode, "request_restart") as restart:
            gcode.run_script_from_command("SAVE_CONFIG")
        restart.assert_called_once_with("restart")
        parsed = configfile.read_main_config()
        cfg = parsed.getsection("verified_homing")
        assert cfg.getfloat("x_reference") == 288.25 and cfg.getfloat("y_reference") == 241.
        assert parsed.getsection("stepper_x").getfloat("position_max") == 249.5
        gcode.run_script_from_command("M112")
        assert printer.is_shutdown()
        logging.info("KVH_NATIVE_PASS")
        printer.request_exit("exit")


def check_host(printer, bdsensor, expect_cleanup, fail_restore):
    from extras.homing import HomingMove
    from extras.tmc import TMCVirtualPinHelper

    toolhead = printer.lookup_object("toolhead")
    gcode = printer.lookup_object("gcode")
    kin = toolhead.get_kinematics()
    now = printer.get_reactor().monotonic
    rail = kin.rails[0]
    endstop, _ = rail.get_endstops()[0]
    assert endstop.get_mcu().is_fileoutput()
    assert {s.get_name() for s in endstop.get_steppers()} == {"stepper_x", "stepper_y"}
    x_info, y_info = (r.get_homing_info() for r in kin.rails[:2])
    assert rail.get_range() == (-34.0, 249.5) and x_info.speed == 75
    assert not x_info.positive_dir and y_info.positive_dir
    gcode.run_script_from_command("G28 X")
    assert toolhead.get_status(now())["homed_axes"] == "x"
    assert abs(toolhead.get_position()[0] + 34) < 0.02
    gcode.run_script_from_command("G28 Y")
    assert toolhead.get_status(now())["homed_axes"] == "xy"
    assert abs(toolhead.get_position()[1] - 238.5) < 0.02
    gcode.run_script_from_command("G28 Z")
    gcode.run_script_from_command("G1 Z10 F240")
    probe_output = []
    gcode.register_output_handler(probe_output.append)
    gcode.run_script_from_command("PROBE")
    assert any("probe at" in line.lower() or "probe: at" in line.lower()
               for line in probe_output), probe_output
    probe = attach_bdsensor_callbacks(printer, bdsensor) if bdsensor else None

    # Read the native objects through both a synchronous callback and a macro.
    snapshots = []
    macro_axes = []
    printer.register_event_handler("toolhead:set_position", lambda: snapshots.append(
        (toolhead.get_status(now())["homed_axes"], toolhead.get_position()[0])))
    gcode.register_command("CHECK_NATIVE_STATUS", lambda cmd: macro_axes.append(cmd.get("AXES")))
    modern = hasattr(toolhead, "extra_axes")
    position = toolhead.get_position()
    position[:3] = [-10, 100, 10]
    toolhead.set_position(position, homing_axes="xyz" if modern else (0, 1, 2))
    assert snapshots[-1] == ("xyz", -10)
    gcode.run_script_from_command("OBSERVE_X")
    assert macro_axes == ["xyz"]

    helpers = [cb.__self__ for cb in printer.event_handlers["homing:homing_move_begin"]
               if isinstance(getattr(cb, "__self__", None), TMCVirtualPinHelper)]
    helper, = [item for item in helpers if item.mcu_endstop is endstop]
    assert len(helpers) == 2
    gcode.run_script_from_command("SET_TMC_CURRENT STEPPER=stepper_x CURRENT=0.7")
    gcode.run_script_from_command("SET_TMC_CURRENT STEPPER=stepper_y CURRENT=0.75")
    drivers = [printer.lookup_object(f"tmc2209 stepper_{axis}") for axis in "xy"]

    def currents():
        status = [driver.get_status(now()) for driver in drivers]
        return [(item["run_current"], item["hold_current"]) for item in status]

    baseline = dict(helper.fields.registers)
    runtime_currents = currents()
    assert all(0.65 < current < 0.8 for pair in runtime_currents for current in pair)
    events = []
    printer.register_event_handler("homing:homing_move_begin", lambda move: events.append("begin"))
    printer.register_event_handler("homing:homing_move_end", lambda move: events.append("end"))

    def home(target, probe=True):
        kwargs = ({'verified': expect_cleanup} if 'verified' in
                  inspect.signature(HomingMove).parameters else {})
        move = HomingMove(printer, rail.get_endstops(), **kwargs)
        pos = toolhead.get_position()
        pos[0] = target
        pos = move.homing_move(pos, x_info.speed, probe_pos=probe)
        captured = {sp.stepper_name: sp for sp in move.stepper_positions}
        assert captured.keys() == {"stepper_x", "stepper_y"}
        return pos, captured

    def assert_driver_restored():
        # A previously absent zero-valued register may be cached after a home.
        current_registers = helper.fields.registers
        assert all(current_registers.get(key, 0) == baseline.get(key, 0)
                   for key in current_registers.keys() | baseline.keys())
        assert currents() == runtime_currents

    with (patch.object(endstop, "home_start", wraps=endstop.home_start) as start,
          patch.object(endstop, "home_wait", wraps=endstop.home_wait) as wait):
        left, first = home(-34)
        right, second = home(249.5)
        assert start.call_count == wait.call_count == 2
    assert abs(left[0] + 34) < 0.02 and abs(right[0] - 249.5) < 0.02, (left, right)
    assert events == ["begin", "end", "begin", "end"]
    if probe is not None:
        assert not probe.mock_calls and probe.homing == 0
        printer.send_event("homing:home_rails_begin", None, [rail])
        assert probe.homing == 1 and not probe.mock_calls
    delta = {name: (second[name].trig_pos - first[name].trig_pos) * sp.stepper.get_step_dist()
             for name, sp in first.items()}
    delta["stepper_z"] = 0
    x, y, _ = kin.calc_position(delta)
    assert abs(x - 283.5) < 0.02 and abs(y) < 0.02, (x, y)
    assert_driver_restored()

    # Real file-output arm and stop, then synthesize a lost trigger response.
    wait = endstop.home_wait

    def lost_response(end_time, *args):
        wait(end_time, *args)
        raise printer.command_error("fixture communication timeout")

    with patch.object(endstop, "home_wait", side_effect=lost_response):
        expect_error(printer, "fixture communication timeout", lambda: home(200))
    assert events[-2:] == ["begin", "end"]
    assert_driver_restored()

    enable = printer.lookup_object("stepper_enable")
    status = lambda: toolhead.get_status(now())["homed_axes"]
    motor_state = {s.get_name(): enable.lookup_enable(s.get_name()).is_motor_enabled()
                   for s in kin.get_steppers()}
    assert motor_state["stepper_x"] and motor_state["stepper_y"]
    if modern:
        kin.clear_homing_state("x")
        assert status() == "yz"
    else:
        kin._motor_off(toolhead.get_last_move_time())
        assert status() == ""
    assert motor_state == {name: enable.lookup_enable(name).is_motor_enabled()
                           for name in motor_state}

    current = toolhead.get_position()
    current[0] -= 1
    expect_error(printer, "Must home axis first", lambda: toolhead.move(current, 5))
    expect_error(printer, "Must home axis first", lambda: home(current[0]))
    assert "x" not in status()
    # Enabled ForceMove can relabel and revalidate a cleared X axis.
    gcode.run_script_from_command(
        "SET_KINEMATIC_POSITION X=100 SET_HOMED=X" if modern
        else "SET_KINEMATIC_POSITION X=100")
    assert "x" in status()
    gcode.run_script_from_command("OBSERVE_X")
    assert "x" in macro_axes[-1]

    # Supply a two-step trigger/halt difference while leaving native position
    # accounting, endstop transport, and checked release motion in place.
    with patch_history(endstop):
        _, overrun = home(249.5, probe=False)
    assert all(sp.halt_pos - sp.trig_pos == 2 for sp in overrun.values())
    halted = toolhead.get_position()
    assert abs(halted[0] - 249.525) < 0.001, halted
    assert snapshots[-1][1] == halted[0]
    target = halted.copy()
    target[0] += 1
    expect_error(printer, "Move out of range", lambda: toolhead.move(target, 5))
    target[0] = 247.5
    toolhead.move(target, 5)
    toolhead.wait_moves()
    assert toolhead.get_position()[0] == 247.5

    # Lose the host acknowledgement after a real file-output arm. The stock
    # move never enters its wait/cancel path. Clean up this known fixture state
    # explicitly before injecting the separate driver preparation fault.
    arm = endstop.home_start
    active = []
    printer.register_event_handler("homing:homing_move_begin", active.append)

    def interrupted_arm(*args, **kwargs):
        arm(*args, **kwargs)
        raise printer.command_error("fixture lost arm acknowledgement")

    with (patch.object(endstop, "home_start", side_effect=interrupted_arm),
          patch.object(endstop, "home_wait", wraps=endstop.home_wait) as stop):
        expect_error(printer, "fixture lost arm acknowledgement", lambda: home(190))
        stop.assert_not_called()
    assert events[-1] == "begin"
    if expect_cleanup:
        assert endstop._home_state == "idle"
    else:
        endstop.home_wait(toolhead.get_last_move_time())
        helper.handle_homing_move_end(active[-1])
    assert_driver_restored()

    # Inject one failed transport write after the native helper has started
    # mutating state. HomingMove does not reach its end event on this path.
    send = helper.mcu_tmc.set_register
    calls = []

    def fail_partial(name, value, *args, **kwargs):
        calls.append(name)
        if len(calls) == 2:
            raise printer.command_error("fixture partial UART setup")
        if fail_restore and len(calls) == 3:
            raise printer.command_error("fixture unavailable UART restoration")
        return send(name, value, *args, **kwargs)

    before_events = list(events)
    modern_cleanup = modern and hasattr(helper.mcu_tmc, "write_homing_register")
    failure = ("fixture unavailable UART restoration" if fail_restore and not modern_cleanup
               else "fixture partial UART setup")
    with patch.object(helper.mcu_tmc, "set_register", side_effect=fail_partial):
        error = expect_error(printer, failure, lambda: home(90))
    assert events == before_events
    if not expect_cleanup:
        assert len(calls) == 2 and dict(helper.fields.registers) != baseline
    elif fail_restore:
        assert printer.is_shutdown() and len(calls) >= 4
        if modern_cleanup:
            assert "fixture partial UART setup" in str(error)
        else:
            original = error.__context__
            assert "fixture partial UART setup" in str(original), repr(original)
    else:
        assert len(calls) >= 4
        assert_driver_restored()
        check_two_endstops(printer, toolhead, rail, kin.rails[1])
        assert_driver_restored()
        gcode.run_script_from_command("G28 X")
        assert "x" in status() and abs(toolhead.get_position()[0] + 34) < 0.02
        assert_driver_restored()

    if not fail_restore:
        # Native emergency stop is still registered after the homing tests.
        gcode.run_script_from_command("M112")
    assert printer.is_shutdown()
    expect_error(printer, "shutdown", lambda: gcode.run_script_from_command("G1 X90"))
    logging.info("KVH_NATIVE_PASS")
    printer.request_exit("exit")


def check_two_endstops(printer, toolhead, first, second):
    from extras.homing import HomingMove

    endstops = first.get_endstops() + second.get_endstops()
    one, two = (endstop for endstop, _ in endstops)
    arm_second = two.home_start
    cancel_one, cancel_two = one.home_cancel, two.home_cancel
    cancelled = []

    def lost_second_ack(*args, **kwargs):
        arm_second(*args, **kwargs)
        raise printer.command_error("fixture lost second arm acknowledgement")

    def cancel(endstop, action, *args):
        cancelled.append(endstop)
        action(*args)

    with (patch.object(two, "home_start", side_effect=lost_second_ack),
          patch.object(one, "home_cancel", side_effect=lambda *args: cancel(one, cancel_one, *args)),
          patch.object(two, "home_cancel", side_effect=lambda *args: cancel(two, cancel_two, *args))):
        kwargs = ({'verified': True} if 'verified' in
                  inspect.signature(HomingMove).parameters else {})
        move = HomingMove(printer, endstops, **kwargs)
        position = toolhead.get_position()
        position[0] -= 1
        expect_error(printer, "lost second arm acknowledgement",
                     lambda: move.homing_move(position, 5, probe_pos=True))
    assert cancelled == [two, one]
    assert all(endstop._home_state == "idle" for endstop in (one, two))


def attach_bdsensor_callbacks(printer, source):
    spec = importlib.util.spec_from_file_location("extras.BDsensor", source)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    probe = Mock()
    probe.homing = 0
    wrapper = module.BDPrinterProbe.__new__(module.BDPrinterProbe)
    wrapper.mcu_probe = probe
    wrapper.multi_probe_pending = False
    for event, handler in (
        ("homing:homing_move_begin", wrapper._handle_homing_move_begin),
        ("homing:homing_move_end", wrapper._handle_homing_move_end),
        ("homing:home_rails_begin", wrapper._handle_home_rails_begin),
        ("homing:home_rails_end", wrapper._handle_home_rails_end),
        ("gcode:command_error", wrapper._handle_command_error),
    ):
        printer.register_event_handler(event, handler)
    return probe


def patch_history(endstop):
    stack = ExitStack()
    for stepper in endstop.get_steppers():
        stack.enter_context(patch.object(
            stepper, "get_past_mcu_position",
            side_effect=lambda time, motor=stepper: motor.get_mcu_position() - 2))
    return stack


def expect_error(printer, message, operation):
    try:
        operation()
    except printer.command_error as error:
        assert message.lower() in str(error).lower(), str(error)
        return error
    else:
        raise AssertionError(f"Expected command error containing {message}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("klipper", type=Path)
    parser.add_argument("dictionary", type=Path)
    parser.add_argument("--bdsensor", type=Path, help="trusted private legacy source file")
    parser.add_argument("--expect-cleanup", action="store_true")
    parser.add_argument("--fail-restore", action="store_true")
    parser.add_argument("--verify", nargs=2, metavar=("AXIS", "SCENARIO"))
    parser.add_argument("--readiness", action="store_true")
    parser.add_argument("--native-kvh", choices=("disabled", "preview", "motion", "motion-safe-z", "motion-override", "motion-reverse", "motion-calibration", "motion-rename", "motion-artsy"))
    parser.add_argument("--artsy-start-macros", type=Path, help="trusted private Artsy macro export")
    args = parser.parse_args()
    native_motion = (args.native_kvh or "").startswith("motion")
    if args.fail_restore and not args.expect_cleanup:
        parser.error("--fail-restore requires --expect-cleanup")
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        source = args.klipper.resolve() / "klippy"
        if args.native_kvh:
            source = Path(shutil.copytree(source, root / "klippy"))
            extra = Path(__file__).resolve().parents[2] / "extras" / "verified_homing.py"
            shutil.copy2(extra, source / "extras")
            if native_motion:
                repo = extra.parents[1]
                shutil.copy2(repo / "scripts/artsy_phase4a_observer.py", source / "kvh_pair_engine.py")
                shutil.copy2(repo / "offline/verified_homing.py", source)
                shutil.copy2(repo / "extras/verified_homing_reachability.py", source / "extras")
        sys.path.insert(0, str(source))
        import klippy

        read_config = klippy.Printer._read_config

        def read_fixture(printer):
            read_config(printer)
            if native_motion:
                config = printer.lookup_object("configfile").read_main_config()
                printer.load_object(config, "heaters")
            gcode = printer.lookup_object("gcode")
            if args.verify:
                from private_reference import check_private_reference
                axis, scenario = args.verify
                gcode.register_command("CHECK_NATIVE_HOST",
                                       lambda command: check_private_reference(printer, axis, scenario, args.readiness))
            else:
                def check(command):
                    if native_motion:
                        return check_native_verified_command(printer, args.native_kvh == "motion-calibration",
                                                             args.native_kvh == "motion-artsy")
                    if args.native_kvh:
                        check_native_kvh(printer, args.native_kvh == "preview")
                    check_host(printer, args.bdsensor, args.expect_cleanup, args.fail_restore)

                gcode.register_command("CHECK_NATIVE_HOST", check)

        commands = root / "test.gcode"
        commands.write_text("CHECK_NATIVE_HOST\n")
        (root / "print.gcode").write_text("G4 P0\n")
        config = root / "corexy.cfg"
        config_text = Path(__file__).with_name("corexy.cfg").read_text()
        if args.native_kvh:
            config_text += "\n[verified_homing]\n"
            if args.native_kvh == "preview":
                config_text += "enabled: true\n"
                config_text += "\n[gcode_macro CHECK_KVH_MACRO]\ngcode:\n    VERIFIED_HOMING_STATUS\n"
            if native_motion:
                config_text += """enabled: true
homing_current: 0.7
x_release_distance: 5
y_release_distance: 5
release_settle: 1
x_reference: 288
x_extension: 15
x_tolerance: 1
y_reference: 241
y_extension: 15
y_tolerance: 1

[gcode_macro CHECK_KVH_MOTION_MACRO]
gcode:
    VERIFIED_HOME AXES=YX CLEARANCE=1
"""
            config_text += "\n[fan]\npin: gpio15\n"
            for axis in "xy":
                section = "[stepper_" + axis + "]"
                config_text = config_text.replace(
                    section, section + "\nsecond_homing_speed: 75\nhoming_retract_speed: 20", 1)
            if args.native_kvh == "motion-calibration":
                config_text = config_text.replace("y_reference: 241\n", "")
            if args.native_kvh == "motion-reverse":
                config_text = config_text.replace("second_homing_speed: 75", "second_homing_speed: 82")
                config_text = config_text.replace("homing_retract_speed: 20", "homing_retract_speed: 90")
                config_text = config_text.replace("position_endstop: -34", "position_endstop: 249.5")
                config_text = config_text.replace("position_endstop: 238.5", "position_endstop: 0")
            if args.native_kvh == "motion-safe-z":
                config_text += "\n[safe_z_home]\nhome_xy_position: 100,100\n"
            elif args.native_kvh == "motion-override":
                config_text += """
[homing_override]
axes: xyz
gcode:
    G28 {rawparams}
"""
            elif args.native_kvh == "motion-artsy":
                config_text = config_text.replace("homing_current: 0.7", "homing_current: 0.7\ng28_mode: policy")
                config_text += "\n" + (repo / "config/artsy-verified-g28.cfg").read_text()
            elif args.native_kvh == "motion-rename":
                config_text += """
[gcode_macro G28]
rename_existing: G28.1
gcode:
    G28.1 {rawparams}
"""
        if args.verify and args.verify[1] == "artsy-accept-command-xy":
            config_text += "\n[gcode_macro TEST_VERIFY_Y]\ngcode:\n    KVH_VERIFY_Y\n"
        if args.verify and args.verify[1] in {"artsy-verify-xy-clear", "artsy-verify-xy-corridor"}:
            config_text = config_text.replace("position_max: 249.5", "position_max: 243")
        z_handoff = args.verify and args.verify[1].startswith("artsy-accept-live-xyz")
        if z_handoff:
            config_text = config_text.replace("endstop_pin: ^gpio13\nposition_endstop: 0",
                                              "endstop_pin: probe:z_virtual_endstop\n"
                                              "position_min: -6\nhoming_retract_dist: 5")
            config_text += """
x_offset: 27.26

[bed_mesh]
mesh_min: 15, 5
mesh_max: 225, 230
zero_reference_position: 118.5, 118.5

[homing_override]
axes: xyz
set_position_z: 0
gcode:
    BED_MESH_CLEAR
    G90
    G0 Z15 F600
    G28 Z

[pause_resume]

[bed_mesh default]
version: 1
points:
    0, 0, 0
    0, 0, 0
    0, 0, 0
x_count: 3
y_count: 3
mesh_x_pps: 2
mesh_y_pps: 2
algo: lagrange
tension: 0.2
min_x: 15
max_x: 225
min_y: 5
max_y: 230
"""
            start_macro = '''[gcode_macro START_PRINT]
gcode:
    CLEAR_PAUSE
    {% if printer.toolhead.homed_axes != "xyz" %}
        G28
        G34
    {% endif %}
    BED_MESH_PROFILE LOAD="default"
'''
            if args.artsy_start_macros:
                import re
                macros = args.artsy_start_macros.read_text()
                start_macro = re.search(r"^\[gcode_macro START_PRINT\].*?(?=^\[|\Z)",
                                        macros, re.M | re.S).group()
            config_text += "\n" + start_macro
        config.write_text(config_text.replace("__FIXTURE_SD__", directory))
        if args.verify and args.verify[1] == "artsy-verify-xy-print-handoff":
            sys.path.insert(1, str(Path(__file__).resolve().parents[2]))
            from scripts.artsy_x_acceptance import candidate_overlay
            overlay = root / "candidate-x.cfg"
            overlay.write_text(candidate_overlay(config, 238.))
            assert "position_max: 249.5" in config.read_text()
            config = overlay
        if z_handoff or (args.verify and args.verify[1] == "artsy-accept-live-xy"):
            sys.path.insert(1, str(Path(__file__).resolve().parents[2]))
            from scripts.artsy_phase4a_observer import apply_candidate_x_limit
            import configfile

            # This required calibration exists only in the main file autosave block.
            config_text = config.read_text().replace("z_offset: 0", "")
            config.write_text(config_text + "\n" + configfile.AUTOSAVE_HEADER + "#*# [probe]\n#*# z_offset = 0\n")
            read_main_config = configfile.PrinterConfig.read_main_config

            def read_candidate_config(settings):
                parsed = read_main_config(settings)
                assert parsed.getsection("probe").getfloat("z_offset") == 0.
                return apply_candidate_x_limit(parsed, 237.)

            configfile.PrinterConfig.read_main_config = read_candidate_config
        sys.argv = ["klippy.py", str(config),
                    "-i", str(commands), "-o", str(root / "mcu.bin"),
                    "-d", str(args.dictionary.resolve()), "-l", str(root / "host.log")]
        with patch.object(klippy.Printer, "_read_config", read_fixture):
            try:
                klippy.main()
            except SystemExit as error:
                # Klippy debug-input exits -1 on shutdown. Require both the
                # native exit code and the assertion sentinel after M112.
                if error.code != -1:
                    raise
            else:
                raise RuntimeError("Klippy did not report the expected shutdown exit")
        log = (root / "host.log").read_text()
        if "KVH_NATIVE_PASS" not in log:
            raise RuntimeError(log)
        print(f"Native host checks passed ({args.klipper.name})")


if __name__ == "__main__":
    main()
