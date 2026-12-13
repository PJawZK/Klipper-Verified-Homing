"""Exercise the experimental reference only in the file-output host fixture."""

import logging
from contextlib import ExitStack, nullcontext
from pathlib import Path
import sys
from unittest.mock import Mock, patch

sys.path.insert(1, str(Path(__file__).resolve().parents[2]))
from offline.verified_homing import Capture, Release, VerificationError, verify_axis
from run_host import expect_error


class NativeFixture:
    def __init__(self, toolhead, axis, scenario, readiness):
        self.toolhead = toolhead
        self.axis = axis
        self.scenario = scenario
        self.readiness = readiness
        self.rail = toolhead.get_kinematics().rails[axis]
        self.endstop, _ = self.rail.get_endstops()[0]
        self.steppers = self.endstop.get_steppers()
        self.ref = None
        self.seek_count = 0
        self.counter_provenance = None

    def invalidate(self, axis):
        lo, hi = self.rail.get_range()
        # The synthetic fixture starts in its configured contact envelope.
        # These bounds are not a physical search authorization.
        if self.scenario == "normal-overrun":
            lo, hi = lo - 0.15, hi + 0.15
        self.ref = self.toolhead.begin_homing_reference(axis, (lo, hi))
        if hasattr(self.steppers[0], "get_counter_provenance"):
            self.counter_provenance = self.provenance()
        if self.readiness:
            printer = self.toolhead.printer
            expect_error(printer, "two completed seeks",
                         lambda: self.toolhead.finish_homing_reference(self.ref, lo))
            expect_error(printer, "oppose the completed seek",
                         lambda: self.toolhead.release_homing_reference(self.ref, 1, 3))
        return True

    def provenance(self):
        return {motor.get_name(): motor.get_counter_provenance() for motor in self.steppers}

    def check_provenance(self):
        if self.counter_provenance is not None and self.counter_provenance != self.provenance():
            raise VerificationError("Native counter provenance changed")

    def counters(self):
        self.check_provenance()
        self.toolhead.flush_step_generation()
        return {s.get_name(): s.get_mcu_position() for s in self.steppers}

    def release_and_settle(self, axis, direction, budget):
        distance = direction * (budget + 1 if self.scenario == "release" else 2)
        before = self.counters()
        if self.readiness:
            expect_error(self.toolhead.printer, "oppose the completed seek",
                         lambda: self.toolhead.release_homing_reference(self.ref, -distance, budget))
        self.toolhead.release_homing_reference(self.ref, distance, budget)
        self.toolhead.wait_moves()
        return Release(before, self.counters(), 0)

    def accept(self, axis, position):
        self.check_provenance()
        self.toolhead.finish_homing_reference(self.ref, position)
        self.ref = None
        return True

    def reject(self, axis):
        if self.ref is not None:
            if self.ref.closing and self.toolhead.printer.is_shutdown():
                status = self.toolhead.get_status(self.toolhead.printer.get_reactor().monotonic())
                return "xy"[axis] not in status["homed_axes"]
            self.toolhead.finish_homing_reference(self.ref)
            self.ref = None
        return True

    def shutdown(self):
        self.toolhead.printer.invoke_shutdown("Verified reference fixture failed")


def native_capture(fixture, axis, direction, speed, budget):
    from extras.homing import HomingMove

    fixture.check_provenance()
    fixture.seek_count += 1
    toolhead = fixture.toolhead
    pos = toolhead.get_position(homing_ref=fixture.ref)
    target = fixture.rail.get_range()[direction > 0]
    if fixture.scenario == "travel" and fixture.seek_count == 2:
        target -= direction * 2
    overrun = 0.0
    if fixture.scenario == "overrun":
        overrun = 0.5
    elif fixture.scenario == "normal-overrun" and fixture.seek_count == 2:
        overrun = 0.125
        target += direction * overrun
    distance = direction * (target - pos[axis])
    if not 0 < distance <= budget:
        raise VerificationError("Fixture target outside leg budget")
    pos[axis] = target
    move = HomingMove(toolhead.printer, fixture.rail.get_endstops(), homing_ref=fixture.ref)
    with ExitStack() as stack:
        if overrun:
            for motor in fixture.steppers:
                sign = -1 if axis == 1 and motor.get_name() == "stepper_y" else 1
                steps = round(direction * sign * overrun / motor.get_step_dist())
                stack.enter_context(patch.object(
                    motor, "get_past_mcu_position",
                    side_effect=lambda time, stepper=motor, offset=steps:
                        stepper.get_mcu_position() - offset))
        move.homing_move(pos, speed, probe_pos=True)
    fixture.check_provenance()
    by_name = {sp.stepper_name: sp for sp in move.stepper_positions}
    return Capture(*({name: getattr(sp, field) for name, sp in by_name.items()}
                     for field in ("start_pos", "trig_pos", "halt_pos")), 0)


def check_private_reference(printer, axis_name, scenario, readiness=False):
    axis_name = axis_name.lower()
    axis = "xy".index(axis_name)
    toolhead = printer.lookup_object("toolhead")
    gcode = printer.lookup_object("gcode")
    sd = printer.lookup_object("virtual_sdcard")
    kin = toolhead.get_kinematics()
    now = printer.get_reactor().monotonic
    assert toolhead.mcu.is_fileoutput()
    assert toolhead._homing_reference is None
    with patch.object(toolhead.mcu, "is_fileoutput", return_value=False):
        expect_error(printer, "Unsupported private homing reference",
                     lambda: toolhead.begin_homing_reference(axis, (-50, 250)))
    with patch.dict(printer.get_start_args(), {"apiserver": "unused-fixture-socket"}):
        expect_error(printer, "Unsupported private homing reference",
                     lambda: toolhead.begin_homing_reference(axis, (-50, 250)))
    if scenario.startswith("artsy-accept-live-xyz"):
        override = printer.lookup_object("homing_override")
        with patch.object(override, "in_script", True):
            gcode.run_script_from_command("G28 X\nG28 Y")
    else:
        gcode.run_script_from_command("G28 X\nG28 Y")
    assert toolhead.get_status(now())["homed_axes"] == "xy"
    fixture = NativeFixture(toolhead, axis, scenario, readiness)
    gcode.run_script_from_command("SET_TMC_CURRENT STEPPER=stepper_x CURRENT=0.7")
    gcode.run_script_from_command("SET_TMC_CURRENT STEPPER=stepper_y CURRENT=0.75")
    drivers = [printer.lookup_object(f"tmc2209 stepper_{letter}") for letter in "xy"]

    def currents():
        native_status = [driver.get_status(now()) for driver in drivers]
        return [(item["run_current"], item["hold_current"]) for item in native_status]

    initial_currents = currents()
    lo, hi = fixture.rail.get_range()
    origin = toolhead.get_position()
    origin[axis] = (lo + hi) / 2
    toolhead.move(origin, 10)
    toolhead.wait_moves()
    unrelated = "yx"[axis]

    if scenario in ("observe", "observe-epoch"):
        check_observation(printer, toolhead, gcode, axis_name, axis, scenario, fixture)
        return
    if scenario == "artsy-observation-only":
        check_artsy_core_observation(printer, toolhead, gcode, fixture)
        return
    if scenario in ("artsy-observer-wrapper", "artsy-observer-no-trigger", "artsy-development-session"):
        check_artsy_observer_wrapper(printer, toolhead, gcode, scenario)
        return
    if scenario in ("artsy-bidirectional-session", "artsy-adaptive-session",
                    "artsy-accept-auto", "artsy-accept-double", "artsy-reject-double",
                    "artsy-accept-callback-failure", "artsy-accept-live-admission",
                    "artsy-accept-live-traverse", "artsy-accept-command-xy",
                    "artsy-accept-live-normal-command", "artsy-accept-live-first-x",
                    "artsy-accept-live-first-x-miss", "artsy-accept-live-x-pair",
                    "artsy-accept-live-x-pair-miss", "artsy-accept-live-x-pair-first-miss", "artsy-accept-live-x-pair-adaptive", "artsy-verify-xy-clear",
                    "artsy-verify-xy-corridor", "artsy-verify-xy-short-span",
                    "artsy-verify-xy-print-handoff", "artsy-accept-live-xy",
                    "artsy-accept-live-xyz", "artsy-accept-live-xyz-miss"):
        check_artsy_bidirectional_wrapper(printer, toolhead, gcode, scenario)
        return
    if scenario == "active-sd":
        def check_sd(command):
            assert sd.is_active() and sd.is_cmd_from_sd()
            expect_error(printer, "print pending", lambda: fixture.invalidate(axis))
            assert toolhead._homing_reference is None
            gcode.run_script_from_command("M112")
            finish(printer, gcode)
        gcode.register_command("CHECK_SD_ACTIVE", check_sd)
        Path(sd.sdcard_dirname, "print.gcode").write_text("CHECK_SD_ACTIVE\n")
        gcode.run_script_from_command("SDCARD_PRINT_FILE FILENAME=print.gcode")
        return

    gcode.run_script_from_command("M23 print.gcode")
    expect_error(printer, "print pending", lambda: fixture.invalidate(axis))
    sd.do_resume()
    assert sd.is_active() and not sd.is_cmd_from_sd()
    expect_error(printer, "print pending", lambda: fixture.invalidate(axis))
    # Clear the scheduled fixture before letting the reactor run it.
    sd.reactor.unregister_timer(sd.work_timer)
    sd.work_timer = None
    sd.do_cancel()

    status = lambda: toolhead.get_status(now())
    motion_report = printer.lookup_object("motion_report")
    live_position = lambda: list(motion_report.get_status(now())["live_position"])
    disclosures = []
    observed = []
    macro = printer.lookup_object("gcode_macro OBSERVE_X")
    force = printer.lookup_object("force_move")
    def publish():
        disclosures.append(status())
        expect_error(printer, "blocks motion", lambda: toolhead.move(origin, 5))

    printer.register_event_handler("toolhead:set_position", publish)

    def observe(move):
        observed.append(status())
        assert status()["homed_axes"] == unrelated
        assert list(status()["position"]) == origin
        assert toolhead.get_position() == origin
        assert live_position() == origin
        if readiness:
            reported = motion_report.get_status(now())
            assert reported["private_reference"] and reported["live_velocity"] is None
            gcode.run_script_from_command("STATUS\nM115")
        assert macro.template.render().strip() == f"CHECK_NATIVE_STATUS AXES={unrelated}"
        from extras.homing import HomingMove
        conflicting = HomingMove(printer, fixture.rail.get_endstops())
        for operation in (
            lambda: conflicting.homing_move(origin, 5, probe_pos=True),
            lambda: toolhead.move(origin, 5),
            lambda: toolhead.set_position(origin),
            lambda: force.manual_move(fixture.steppers[0], 1, 5),
            sd.do_resume,
            lambda: gcode.run_script_from_command("G1 X12"),
            lambda: gcode.run_script_from_command("SET_KINEMATIC_POSITION X12"),
            lambda: gcode.run_script_from_command("SDCARD_PRINT_FILE FILENAME=print.gcode"),
        ):
            expect_error(printer, "blocks motion", operation)
        assert not sd.is_active()
        expect_error(printer, "busy", lambda: toolhead.finish_homing_reference(
            fixture.ref, fixture.rail.get_range()[0]))
        if scenario == "callback":
            raise RuntimeError("fixture callback failed")
        if scenario == "m112":
            gcode.run_script_from_command("M112")

    printer.register_event_handler("homing:homing_move_begin", observe)
    printer.register_event_handler("homing:homing_move_end", observe)
    if scenario == "commit":
        def fail_commit():
            raise RuntimeError("fixture commit callback failed")
        printer.register_event_handler("toolhead:set_position", fail_commit)

    def lost_wait(end_time, *args):
        stop(end_time, *args)
        raise printer.command_error("fixture lost trigger response")

    def lost_arm(*args, **kwargs):
        arm(*args, **kwargs)
        raise printer.command_error("fixture lost arm acknowledgement")

    def fail_restore(pos, axes):
        if tuple(pos) == tuple(origin):
            raise RuntimeError("fixture abort reset failed")
        return set_position(pos, axes)

    with_context = {
        "comm": lambda: patch.object(fixture.endstop, "home_wait", side_effect=lost_wait),
        "arm": lambda: patch.object(fixture.endstop, "home_start", side_effect=lost_arm),
        "abort": lambda: patch.object(toolhead, "_set_position", side_effect=fail_restore),
    }
    stop = fixture.endstop.home_wait
    arm = fixture.endstop.home_start
    set_position = toolhead._set_position
    if scenario == "abort":
        fixture.scenario = "travel"

    distances = {s.get_name(): s.get_step_dist() for s in fixture.steppers}
    enable = printer.lookup_object("stepper_enable")
    def enabled():
        return {name: enable.lookup_enable(name).is_motor_enabled() for name in distances}
    initial_enable = enabled()
    with with_context.get(scenario, nullcontext)():
        if scenario in ("success", "normal-overrun"):
            measured = verify_axis(fixture, kin, fixture.rail, axis, distances, 0.05,
                                   (hi-lo, hi-lo), release_range=(1, 3),
                                   max_overrun=0.25, capture=native_capture)
            assert abs(measured - (hi-lo)) < 0.02
            assert len(observed) == 4 and len(disclosures) == 1
            assert status()["homed_axes"] == "xy"
            expected = lo if axis else hi
            if scenario == "normal-overrun":
                expected += (1 if axis else -1) * (2 - 0.125)
            assert abs(status()["position"][axis] - expected) < 0.02
            assert toolhead._homing_reference is None
            assert live_position() == toolhead.get_position()
            toolhead.move(origin, 5)
            assert currents() == initial_currents
        else:
            expected = {
                "travel": "outside tolerance", "comm": "lost trigger", "arm": "lost arm",
                "overrun": "overrun", "release": "Release outside private homing budget",
                "callback": "callback failed", "commit": "fixture commit callback failed",
                "abort": "abort reset failed", "m112": "blocks motion",
            }[scenario]
            try:
                verify_axis(fixture, kin, fixture.rail, axis, distances, 0.05,
                            (hi-lo, hi-lo), release_range=(1, 3),
                            max_overrun=0.25, capture=native_capture)
            except Exception as error:
                assert expected in str(error), repr(error)
            else:
                raise AssertionError(f"{scenario} unexpectedly accepted")
            assert status()["homed_axes"] == unrelated
            assert len(disclosures) == int(scenario == "commit")
            assert list(status()["position"]) == origin
            assert live_position() == origin
            assert printer.is_shutdown() == (scenario in ("commit", "abort", "m112"))
            if not printer.is_shutdown():
                assert enabled() == initial_enable
                expect_error(printer, "blocks motion", lambda: toolhead.move(origin, 5))
                expect_error(printer, "blocks motion", sd.do_resume)
    if not printer.is_shutdown():
        gcode.run_script_from_command("M112")
    finish(printer, gcode)


def finish(printer, gcode):
    assert printer.is_shutdown()
    expect_error(printer, "shutdown", lambda: gcode.run_script_from_command("G1 X10"))
    logging.info("KVH_NATIVE_PASS")
    printer.request_exit("exit")


def check_observation(printer, toolhead, gcode, axis_name, axis, scenario, fixture):
    import json
    from offline.observe_endpoint import register_observation

    origin = toolhead.get_position()
    low, high = fixture.rail.get_range()
    register_observation(printer, {axis_name: (low, high, (high-low) / 2)})
    output = []
    gcode.register_output_handler(output.append)
    motor = fixture.steppers[0]
    command = lambda: gcode.run_script_from_command(f"KVH_OBSERVE_ENDPOINT AXIS={axis_name}")
    if scenario == "observe-epoch":
        epoch = motor.get_counter_provenance()
        with patch.object(motor, "get_counter_provenance", side_effect=[
                epoch, (epoch[0] + 1, epoch[1])]):
            expect_error(printer, "provenance changed", command)
        assert not any('"reference_accepted"' in entry for entry in output)
    else:
        command()
        report, = [json.loads(entry.removeprefix("// ")) for entry in output
                   if '"reference_accepted"' in entry]
        assert report["axis"] == axis_name and not report["reference_accepted"]
        assert report["trigger"] == report["halt"] and report["cleanup"] == "host_completed"
        assert report["driver_readback"] == "unavailable"
    assert toolhead.get_position() == origin
    assert axis_name not in toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"]
    expect_error(printer, "blocks motion", lambda: toolhead.move(origin, 5))
    gcode.run_script_from_command("M112")
    finish(printer, gcode)


def check_artsy_core_observation(printer, toolhead, gcode, fixture):
    from extras.gcode_button import GCodeButton
    from extras.homing import HomingMove
    from types import SimpleNamespace
    from unittest.mock import Mock

    token = printer._artsy_y_observation = object()
    for index in range(1, 8):
        button = GCodeButton.__new__(GCodeButton)
        button.printer, button.gcode = printer, gcode
        button.name = f"key{index}"
        button.press_template = SimpleNamespace(render=Mock(return_value="SET_LED" if index < 6 else ""))
        button.button_callback(0., True)
        assert button.get_status()["state"] == "PRESSED"
        button.press_template.render.assert_not_called()
    origin = toolhead.get_position()
    target = list(origin)
    target[1] += 119.25
    limits = (origin[1], target[1])
    with patch.object(toolhead.mcu, "is_fileoutput", return_value=False):
        expect_error(printer, "Unsupported private homing reference",
                     lambda: toolhead.begin_homing_reference(1, limits, observation=object()))
        expect_error(printer, "Unsupported private homing reference",
                     lambda: toolhead.begin_homing_reference(0, limits, observation=token))
        expect_error(printer, "Unsupported Artsy observation mode",
                     lambda: toolhead.begin_homing_reference(
                         1, limits, observation=token, observation_direction=-1))
        ref = toolhead.begin_homing_reference(1, limits, observation=token)
    assert ref.observation_only
    expect_error(printer, "blocks ordinary commands", lambda: toolhead.check_homing_command("G28"))
    expect_error(printer, "outside private", lambda: ref.check_move(
        [target[0], target[1] + 1, *target[2:]], 75))
    move = HomingMove(printer, fixture.rail.get_endstops(), homing_ref=ref)
    endstop, _ = fixture.rail.get_endstops()[0]
    home_wait = endstop.home_wait

    def missing_trigger(*args):
        home_wait(*args)
        return 0.

    # Exercise native file-output movement and cleanup, injecting only the
    # missing trigger result. File output itself ordinarily synthesizes a hit.
    with patch.object(endstop, "home_wait", side_effect=missing_trigger):
        move.homing_move(target, 75, probe_pos=True, check_triggered=False)
    assert not move.confirmed_triggers and ref.seek_count == 1
    expect_error(printer, "seek order", lambda: move.homing_move(
        origin, 75, probe_pos=True, check_triggered=False))
    expect_error(printer, "busy or unknown", lambda: toolhead.release_homing_reference(ref, -1, 1))
    expect_error(printer, "requires two", lambda: toolhead.finish_homing_reference(ref, target[1]))
    toolhead.finish_homing_reference(ref)
    assert toolhead.get_position() == origin
    assert "y" not in toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"]
    button.name = "key1"
    button.release_template = SimpleNamespace(render=lambda: "M112")
    # The test command already owns the G-code mutex.
    with patch.object(gcode, "run_script", gcode.run_script_from_command):
        button.button_callback(0., False)
    assert button.get_status()["state"] == "RELEASED"
    assert printer.is_shutdown()
    del printer._artsy_y_observation
    finish(printer, gcode)


def check_artsy_observer_wrapper(printer, toolhead, gcode, scenario):
    import sys
    from offline import verified_homing
    from scripts import artsy_phase4a_observer as observer

    enables = printer.lookup_object("stepper_enable")
    enables.motor_off()
    assert not any(enables.lookup_enable(motor).is_motor_enabled() for motor in observer.MOTORS)
    token = printer._artsy_y_observation = object()
    printer._artsy_dev_session = scenario == "artsy-development-session"
    origin = toolhead.get_position()
    report = {"uart": []}
    admission_checks = iter((False, False, False))
    order = []
    toolhead_wait = toolhead.wait_moves
    original_drip = toolhead.drip_move

    def wait_moves():
        assert "drip" not in order, "Native enable callback entered step generation"
        return toolhead_wait()

    def drip_move(*args, **kwargs):
        assert set(order) == observer.MOTORS, order
        order.append("drip")
        return original_drip(*args, **kwargs)

    with ExitStack() as stack:
        # Exercise the actual observer atop native file-output movement. The
        # first three file-output reads are solely for live admission.
        stack.enter_context(patch.object(toolhead.mcu, "is_fileoutput",
                                        side_effect=lambda: next(admission_checks, True)))
        stack.enter_context(patch.dict(sys.modules, {"verified_homing": verified_homing}))
        # The fixture runs inside a G-code command. The real observer uses a
        # webhook and the native callback can acquire the G-code mutex there.
        stack.enter_context(patch.object(gcode, "get_mutex", return_value=nullcontext()))
        stack.enter_context(patch.object(toolhead, "wait_moves", side_effect=wait_moves))
        stack.enter_context(patch.object(toolhead, "drip_move", side_effect=drip_move))
        for motor in ("stepper_x", "stepper_y"):
            driver = printer.lookup_object("tmc2209 " + motor)
            helper = driver.get_status.__self__
            helper.mcu_phase_offset = None
            original_enable = helper._do_enable

            def delayed_enable(print_time, name=motor, enable=original_enable):
                reactor = printer.get_reactor()
                reactor.pause(reactor.monotonic() + 0.02)
                enable(print_time)
                order.append(name)

            stack.enter_context(patch.object(helper, "_do_enable", side_effect=delayed_enable))
            stack.enter_context(patch.object(driver.mcu_tmc, "read_homing_register",
                                            side_effect=lambda name, deadline, d=driver:
                                            d.fields.registers[name]))
            stack.enter_context(patch.object(driver.mcu_tmc, "write_homing_register",
                                            side_effect=lambda name, value, deadline, mask=0:
                                            "readback_verified" if mask else "write_acknowledged"))
        if scenario == "artsy-observer-no-trigger":
            endstop, _ = toolhead.get_kinematics().rails[1].get_endstops()[0]
            home_wait = endstop.home_wait

            def missing_trigger(*args):
                home_wait(*args)
                return 0.

            stack.enter_context(patch.object(endstop, "home_wait", side_effect=missing_trigger))
            observer.observe(printer, token, report)
            assert report["outcome"] == "no_trigger" and report["trigger"] is None
            assert report["commanded_halt_xy"] == [0., observer.BUDGET]
        else:
            observer.observe(printer, token, report)
            assert report["trigger"] == report["halt"] and report["commanded_overrun_xy"] == [0., 0.]
        if scenario == "artsy-development-session":
            order.clear()
            z_enable = enables.lookup_enable("stepper_z")
            z_before = z_enable.is_motor_enabled()
            observer.release_xy(printer)
            assert not any(enables.lookup_enable(motor).is_motor_enabled() for motor in observer.MOTORS)
            assert z_enable.is_motor_enabled() == z_before
            for motor in observer.MOTORS:
                driver = printer.lookup_object("tmc2209 " + motor)
                assert driver.get_status.__self__.mcu_phase_offset is None
            admission_checks = iter((False, False, False))
            repeat = {"uart": []}
            observer.observe(printer, token, repeat, 80.)
            assert repeat["outcome"] == "trigger" and repeat["safe_to_rollback"]
            assert repeat["commanded_halt_xy"] == [0., 80.]
    assert report["safe_to_rollback"] and report["y_untrusted"]
    assert order[-1] == "drip"
    assert report["current_before"] == report["current_after"]
    assert {row[0] for row in report["uart"] if row[1] == "restore"} == observer.MOTORS
    assert toolhead.get_position() == origin
    del printer._artsy_y_observation
    gcode.run_script_from_command("M112")
    finish(printer, gcode)


def check_artsy_bidirectional_wrapper(printer, toolhead, gcode, scenario):
    """Run actual reverse and paired observer moves on native file output.

    Only live admission and UART replies are simulated. The native private
    reference, step generation, trigger/halt capture and release run unchanged.
    """
    from offline import verified_homing
    from scripts import artsy_phase4a_observer as observer

    enables = printer.lookup_object("stepper_enable")
    enables.motor_off()
    token = printer._artsy_y_observation = object()
    printer._artsy_dev_session = True
    origin = toolhead.get_position()
    native_begin = toolhead.begin_homing_reference
    native_finish = toolhead.finish_homing_reference
    paired_references = []

    def begin(*args, **kwargs):
        # The two admission reads alone see a live host; subsequent native
        # operations continue using the real file-output transport.
        checks = iter((False, False))
        with patch.object(toolhead.mcu, "is_fileoutput",
                          side_effect=lambda: next(checks, True)):
            ref = native_begin(*args, **kwargs)
        if kwargs.get("observation_pair"):
            paired_references.append(ref)
        return ref

    def close(ref, position=None):
        if ref.observation_pair and ref.seek_count == 2:
            expect_error(printer, "requires two",
                         lambda: native_finish(ref, 0.))
        return native_finish(ref, position)

    def verify_closed(report):
        assert report["safe_to_rollback"] and report["y_untrusted"], report
        assert toolhead._homing_reference is None
        assert toolhead.get_position() == origin
        assert "y" not in toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"]

    actual_mutex = gcode.get_mutex()
    with ExitStack() as stack:
        stack.enter_context(patch.object(observer, "_is_live_host", return_value=True))
        stack.enter_context(patch.object(toolhead, "begin_homing_reference", side_effect=begin))
        stack.enter_context(patch.object(toolhead, "finish_homing_reference", side_effect=close))
        stack.enter_context(patch.dict(sys.modules, {"verified_homing": verified_homing}))
        stack.enter_context(patch.object(gcode, "get_mutex", return_value=nullcontext()))
        for motor in observer.MOTORS:
            driver = printer.lookup_object("tmc2209 " + motor)
            driver.get_status.__self__.mcu_phase_offset = None
            stack.enter_context(patch.object(
                driver.mcu_tmc, "read_homing_register",
                side_effect=lambda name, deadline, d=driver: d.fields.registers[name]))
            stack.enter_context(patch.object(
                driver.mcu_tmc, "write_homing_register",
                side_effect=lambda name, value, deadline, mask=0:
                "readback_verified" if mask else "write_acknowledged"))
        if scenario.startswith("artsy-verify-xy-"):
            stack.enter_context(patch.object(toolhead, "begin_homing_reference", native_begin))
            stack.enter_context(patch.object(toolhead, "finish_homing_reference", native_finish))
            stack.enter_context(patch.object(gcode, "get_mutex", return_value=actual_mutex))
            stack.enter_context(patch.object(gcode, "is_fileinput", False))
            assert actual_mutex.test()
            printer._artsy_y_observation = None
            y_policy = observer.adaptive_policy(printer, 12.5, 1., learned=240.)
            short = scenario.endswith("short-span")
            handoff = scenario.endswith("print-handoff")
            x_policy = observer.adaptive_policy(
                printer, 18. if handoff else 13., 1.,
                learned=273.425 if short or handoff else 280., axis=0)
            observer.install_fixture_y_verification(printer, y_policy, x_policy=x_policy)
            corridor = scenario.endswith("corridor")
            native_drip = toolhead.drip_move
            seeks = []

            def trigger(target, *args, **kwargs):
                ref = kwargs["homing_ref"]
                axis = ref.axis
                assert "xy"[axis] not in toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"]
                pos = toolhead.get_position(homing_ref=ref)
                direction = 1 if target[axis] > pos[axis] else -1
                seeks.append((axis, direction))
                if axis == 0 and not corridor:
                    assert pos[1] == observer.ARTSY_Y_PARK
                if axis == 1 and corridor:
                    assert pos[0] > -14.
                target = list(target)
                shortfall = 11. if axis == 1 and direction < 0 else 10.
                if handoff and axis == 0 and direction > 0:
                    shortfall = 16.575
                target[axis] -= direction * shortfall
                return native_drip(target, *args, **kwargs)

            with patch.object(toolhead, "drip_move", side_effect=trigger):
                expect_error(printer, "Establish a clear-X", lambda: gcode.run_script_from_command(
                    "KVH_VERIFY_XY START=unknown"))
                if short:
                    expect_error(printer, "exceeds the verified contacts", lambda: gcode.run_script_from_command(
                        "KVH_VERIFY_XY START=clear"))
                else:
                    start = "corridor" if corridor else "clear"
                    gcode.run_script_from_command(f"KVH_VERIFY_XY START={start}")
            expected = ([(0, 1), (0, -1), (1, 1), (1, -1)] if corridor
                        else [(1, 1), (1, -1), (0, -1), (0, 1)])
            assert seeks == ([] if short else expected)
            if not short:
                assert toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"] == "xy"
                gcode.run_script_from_command("G1 X100 Y100 F600")
                toolhead.wait_moves()
                assert toolhead.get_position()[:2] == [100., 100.]
                if handoff:
                    expect_error(printer, "Must home axis first",
                                 lambda: gcode.run_script_from_command("G1 Z10 F240"))
                    gcode.run_script_from_command("G28 Z")
                    assert toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"] == "xyz"
                    gcode.run_script_from_command("G1 Z10 F240")
                    output = []
                    gcode.register_output_handler(output.append)
                    gcode.run_script_from_command("PROBE")
                    assert any("probe at" in line.lower() or "probe: at" in line.lower()
                               for line in output), output
                    assert toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"] == "xyz"
            gcode.run_script_from_command("M112")
            finish(printer, gcode)
            return
        if scenario.startswith(("artsy-accept-", "artsy-reject-")):
            # Exercise the real isolated admission path, without spoofing a live host.
            stack.enter_context(patch.object(toolhead, "begin_homing_reference", native_begin))
            stack.enter_context(patch.object(toolhead, "finish_homing_reference", native_finish))
            stack.enter_context(patch.object(observer, "_is_live_host", return_value=False))
            printer._artsy_y_observation = None
            z_handoff = scenario.startswith("artsy-accept-live-xyz")
            direct_x_accept = scenario == "artsy-accept-live-xy" or z_handoff
            x_pair = direct_x_accept or scenario.startswith("artsy-accept-live-x-pair")
            adaptive_x = scenario.endswith("-adaptive")
            first_x = x_pair or scenario.startswith("artsy-accept-live-first-x")
            normal_trial = scenario == "artsy-accept-live-normal-command" or first_x
            traverse = scenario == "artsy-accept-live-traverse" or normal_trial
            xmode = scenario == "artsy-accept-command-xy"
            if not (traverse or xmode):
                toolhead.set_position(origin, homing_axes=(0,))
            policy = observer.adaptive_policy(printer, 12.5, 1., learned=240.)
            commit_failure = scenario == "artsy-accept-callback-failure"
            double = scenario in ("artsy-accept-double", "artsy-reject-double", "artsy-accept-live-admission",
                                  "artsy-accept-command-xy", "artsy-accept-live-normal-command")
            live = normal_trial or scenario in ("artsy-accept-live-admission", "artsy-accept-live-traverse")
            if live:
                webhooks = printer.lookup_object("webhooks")
                with patch.object(webhooks, "register_endpoint") as register:
                    observer.install(printer, development=True, acceptance_key="reviewed-key",
                                     x_acceptance=direct_x_accept)
                endpoints = {call.args[0]: call.args[1] for call in register.call_args_list}
                endpoint = endpoints[observer.ENDPOINT_VERIFY_Y]
                if z_handoff:
                    z_endpoint = endpoints[observer.ENDPOINT_Z_HANDOFF]
                    z_request = Mock()
                    z_request.get_str.return_value = "reviewed-key"
                    expect_error(printer, "requires a fresh verified XY", lambda: z_endpoint(z_request))
                    cold_endpoint = endpoints[observer.ENDPOINT_COLD_START]
                    cold_request = Mock()
                    cold_request.get_str.return_value = "reviewed-key"
                    expect_error(printer, "requires a fresh verified XYZ", lambda: cold_endpoint(cold_request))
                if first_x:
                    x_endpoint = endpoints[observer.ENDPOINT_X_ACCEPT if direct_x_accept else observer.ENDPOINT_X_FIRST]
                    x_request = Mock()
                    x_params = {"key": "reviewed-key", "budget": 120.}
                    if x_pair:
                        x_params["opposite_budget"] = 270.
                    if adaptive_x:
                        x_params.update(budget=290., opposite_budget=290., extension=6.5, commissioning=True)
                    x_request.get.side_effect = lambda name, default, **kwargs: x_params.get(name, default)
                    x_request.get_str.side_effect = x_params.__getitem__
                    x_request.get_dict.side_effect = x_params.__getitem__
                    x_request.get_float.side_effect = x_params.__getitem__
                    expect_error(printer, "requires a verified Y corridor park", lambda: x_endpoint(x_request))
                stack.enter_context(patch.object(observer, "_is_live_host", return_value=True))

                def live_begin(*args, **kwargs):
                    # Only admission sees a live MCU. Steps use native file output.
                    with patch.object(toolhead.mcu, "is_fileoutput", return_value=False):
                        return native_begin(*args, **kwargs)

                stack.enter_context(patch.object(toolhead, "begin_homing_reference", side_effect=live_begin))
                request = Mock()
                params = dict(key="wrong", profile=observer.adaptive_profile(printer, policy),
                              extension=12.5, tolerance=1., learned=240., count=2 if double else 1)
                if traverse:
                    params["target_y"] = 118.5 if normal_trial else 233.5
                if normal_trial:
                    params["normal_gcode"] = True
                for accessor in ("get_str", "get_dict", "get_float", "get_int"):
                    getattr(request, accessor).side_effect = params.get
                request.get.side_effect = lambda name, default, **kwargs: params.get(name, default)
                expect_error(printer, "unavailable", lambda: endpoint(request))
                params["key"] = "reviewed-key"
                if normal_trial:
                    assert actual_mutex.test()
                    stack.enter_context(patch.object(gcode, "is_fileinput", False))
                    expect_error(printer, "blocks ordinary commands",
                                 lambda: gcode.run_script_from_command("KVH_VERIFY_Y"))
                if traverse and not normal_trial:
                    params["target_y"] = policy.high
                    expect_error(printer, "inside the Y working range", lambda: endpoint(request))
                    params["target_y"] = 233.5
                # File output does not advance the real MCU idle timer.
                idle = printer.lookup_object("idle_timeout")
                stack.enter_context(patch.object(idle, "get_status",
                                                 side_effect=[{"state": "Printing"}, {"state": "Ready"}]))
            else:
                observer.install_fixture_y_verification(printer, policy, double_check=double,
                                                        experimental_x=xmode)
                if xmode:
                    assert actual_mutex.test()
                    stack.enter_context(patch.object(gcode, "is_fileinput", False))
                    stack.enter_context(patch.object(gcode, "get_mutex", return_value=actual_mutex))
                    expect_error(printer, "requires verified Y",
                                 lambda: gcode.run_script_from_command("KVH_OBSERVE_X EXTENSION=10"))
            native_drip = toolhead.drip_move
            calls = []
            published = []

            def trigger(target, *args, **kwargs):
                now = printer.get_reactor().monotonic()
                assert "y" not in toolhead.get_status(now)["homed_axes"]
                assert toolhead.get_position() == origin
                target = list(target)
                shortfall = (10., 11., 10., 13. if scenario == "artsy-reject-double" else 11.)[len(calls)]
                target[1] += -shortfall if len(calls) % 2 == 0 else shortfall
                calls.append(target[1])
                return native_drip(target, *args, **kwargs)

            def check_private(*args):
                now = printer.get_reactor().monotonic()
                ref = toolhead._homing_reference
                if z_handoff and ref is None:
                    return
                if (xmode or first_x) and ref.axis == 0:
                    assert toolhead.get_position()[1] == 118.5
                    assert toolhead.get_status(now)["homed_axes"] == "y"
                else:
                    assert toolhead.get_position() == origin
                    assert "y" not in toolhead.get_status(now)["homed_axes"]

            def publication():
                published.append(toolhead.get_position()[1])
                if commit_failure:
                    raise printer.command_error("Fixture publication failure")


            printer.register_event_handler("homing:homing_move_begin", check_private)
            printer.register_event_handler("homing:homing_move_end", check_private)
            printer.register_event_handler("toolhead:set_position", publication)
            with patch.object(toolhead, "drip_move", side_effect=trigger):
                if scenario == "artsy-reject-double":
                    expect_error(printer, "does not match", lambda: gcode.run_script_from_command("KVH_VERIFY_Y"))
                elif live:
                    endpoint(request)
                    assert request.send.call_args.args[0]["reference_accepted"]
                elif commit_failure:
                    expect_error(printer, "publication failure",
                                 lambda: gcode.run_script_from_command("KVH_VERIFY_Y"))
                else:
                    gcode.run_script_from_command("TEST_VERIFY_Y" if xmode else "KVH_VERIFY_Y")
            assert len(calls) == (4 if double else 2)
            axes = toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"]
            if commit_failure:
                assert printer.is_shutdown() and "y" not in axes and published == [3.5]
                assert toolhead.get_position() == origin
            elif scenario == "artsy-reject-double":
                assert "x" in axes and "y" not in axes and not published
                assert toolhead.get_position() == origin
            else:
                assert axes == ("y" if traverse or xmode else "xy")
                assert published == [3.5], published
                position = toolhead.get_position()
                expected_y = 118.5 if normal_trial else 233.5 if traverse else 3.5
                assert position[1] == expected_y
                if traverse:
                    report = request.send.call_args.args[0]["traverse"]
                    assert report["commanded_xy"] == [0., expected_y - 3.5]
                    if normal_trial:
                        assert request.send.call_args.args[0]["normal_gcode"] is True
                    assert report["speed"] == 20.
                    expect_error(printer, "unavailable",
                                 lambda: toolhead.move_verified_y(printer._artsy_y_verification, 234., 20.))
                if live:
                    expect_error(printer, "blocks ordinary commands",
                                 lambda: gcode.run_script_from_command("G1 Y4.5 F600"))
                    expect_error(printer, "unavailable", lambda: endpoint(request))
                    expect_error(printer, "blocks motion", lambda: toolhead.move(position, 10.))
                else:
                    gcode.run_script_from_command("G1 Y4.5 F600")
                    toolhead.wait_moves()
                    assert toolhead.get_position()[1] == 4.5
            if first_x:
                if direct_x_accept:
                    x_policy = observer.adaptive_policy(printer, 19., 1., learned=273.425, axis=0)
                    x_params.update(extension=19., tolerance=1., learned=273.425, x_max=237.,
                                    profile=observer.adaptive_profile(printer, x_policy, axis=0))
                park = toolhead.get_position()
                miss = scenario.endswith("-miss") and not z_handoff
                first_miss = scenario.endswith("-first-miss")
                endstop, _ = toolhead.get_kinematics().rails[0].get_endstops()[0]
                native_wait = endstop.home_wait

                x_legs = []

                def x_drip(target, *args, **kwargs):
                    assert toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"] == "y"
                    assert target[1] == park[1]
                    x_legs.append(target[0])
                    second = len(x_legs) == 2
                    if not miss or (x_pair and not second and not first_miss):
                        target = list(target)
                        target[0] += (-16.575 if direct_x_accept else -10.) if second else 10.
                    return native_drip(target, *args, **kwargs)

                def x_wait(*args, **kwargs):
                    when = native_wait(*args, **kwargs)
                    return 0. if miss and (first_miss or not x_pair or len(x_legs) == 2) else when

                with (patch.object(toolhead, "drip_move", side_effect=x_drip) as seek,
                      patch.object(endstop, "home_wait", side_effect=x_wait),
                      patch.object(printer, "send_event", wraps=printer.send_event) as event):
                    x_endpoint(x_request)
                assert seek.call_count == (2 if x_pair and not first_miss else 1)
                result = x_request.send.call_args.args[0]
                expected = "pair_observed" if x_pair else "trigger"
                assert result["outcome"] == ("no_trigger" if miss else expected), result
                assert result["x_untrusted"] is not direct_x_accept
                assert result["y_retained"] and result["safe_to_rollback"], result
                if direct_x_accept:
                    assert result["homed_axes"] == "xy" and result["reference_accepted"]
                    assert abs(result["accepted_x"] - 234.425) < 1.e-9
                if z_handoff:
                    override = printer.lookup_object("homing_override")
                    prior = toolhead.get_position()
                    with patch.object(override.template, "render", return_value="G91\nG28 X"):
                        expect_error(printer, "differs from the reviewed lift",
                                     lambda: observer.home_z_after_xy(printer, result))
                    assert toolhead.get_position() == prior
                    expect_error(printer, "blocks ordinary commands",
                                 lambda: gcode.run_script_from_command("G28 Z"))
                    z_endstop = toolhead.get_kinematics().rails[2].get_endstops()[0][0]
                    if scenario.endswith("-miss"):
                        with patch.object(z_endstop, "home_wait", return_value=0.):
                            expect_error(printer, "No trigger", lambda: z_endpoint(z_request))
                        assert printer.is_shutdown()
                        assert not z_request.send.called
                    else:
                        from greenlet import greenlet

                        def check_probe_scope(*args):
                            def check_other_greenlet():
                                expect_error(printer, "blocks ordinary commands",
                                             lambda: toolhead.check_homing_command("G28"))
                                expect_error(printer, "blocks motion", toolhead.check_homing_reference)
                                toolhead.check_homing_command("M112")

                            greenlet(check_other_greenlet).switch()

                        printer.register_event_handler("homing:home_rails_begin", check_probe_scope)
                        with patch.object(z_endstop, "home_wait", wraps=z_endstop.home_wait) as wait:
                            z_endpoint(z_request)
                        assert wait.call_count == 2
                        xyz = z_request.send.call_args.args[0]
                        assert xyz["safe_to_rollback"] and xyz["homed_axes"] == "xyz"
                        assert xyz["position"][:2] == [91.24, 118.5]
                        assert xyz["probe_xy"] == [118.5, 118.5]
                        macro = printer.lookup_object("gcode_macro START_PRINT")
                        mesh = printer.lookup_object("bed_mesh")
                        with patch.object(macro.template, "render", return_value="G28\nM190 S60"):
                            expect_error(printer, "outside the reviewed cold branch",
                                         lambda: observer.check_cold_start(printer, xyz["position"]))
                        assert mesh.get_mesh() is None
                        expect_error(printer, "blocks ordinary commands",
                                     lambda: gcode.run_script_from_command("START_PRINT"))
                        with patch.object(toolhead, "move", side_effect=AssertionError("Cold start moved")):
                            cold_endpoint(cold_request)
                        assert cold_request.send.call_args.args[0] == {
                            "cold_start_pass": True, "position": xyz["position"],
                            "homed_axes": "xyz", "mesh": "default"}
                        expect_error(printer, "requires a fresh verified XYZ", lambda: cold_endpoint(cold_request))
                    assert printer._kvh_trial_z_dispatch is None
                    expect_error(printer, "requires a fresh verified XY", lambda: z_endpoint(z_request))
                if first_miss:
                    assert "release" not in result and len(result["legs"]) == 1
                elif x_pair:
                    assert result["release"]["commanded_xy"] == [5., 0.]
                    assert result["legs"][1]["budget"] <= (285. if adaptive_x or direct_x_accept else 270.)
                    if adaptive_x:
                        assert result["search_extension"] == 6.5
                        assert result["legs"][0]["trigger_distance"] == 280.
                    if miss:
                        assert "final_release" not in result
                    else:
                        assert result["trigger_to_trigger_xy"] == [273.425 if direct_x_accept else 280. if adaptive_x else 265., 0.]
                        assert result["final_release"]["commanded_xy"] == [-5., 0.]
                else:
                    assert result["commanded_halt_xy"] == [-120. if miss else -110., 0.]
                assert any(call.args[0] == "toolhead:set_position" for call in event.call_args_list) is direct_x_accept
                if adaptive_x:
                    x_legs.clear()
                    with (patch.object(toolhead, "drip_move", side_effect=x_drip),
                          patch.object(endstop, "home_wait", side_effect=x_wait)):
                        x_endpoint(x_request)
                    repeat = x_request.send.call_args.args[0]
                    assert repeat["outcome"] == "pair_observed" and repeat["y_retained"]
                    assert repeat["legs"][0]["start"] == result["final_release"]["end"]
                else:
                    expect_error(printer, "requires a verified Y corridor park", lambda: x_endpoint(x_request))

            if xmode:
                expect_error(printer, "inside the Y59", lambda: gcode.run_script_from_command(
                    "KVH_OBSERVE_X EXTENSION=10"))
                gcode.run_script_from_command("G1 Y118.5 F600")
                toolhead.wait_moves()
                parked = toolhead.get_position()
                assert parked[1] == 118.5
                x_seeks = []

                def x_trigger(target, *args, **kwargs):
                    assert toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"] == "y"
                    assert toolhead.get_position() == parked and target[1] == parked[1]
                    target = list(target)
                    target[0] += 15. if not x_seeks else -8.
                    x_seeks.append(target[0])
                    return native_drip(target, *args, **kwargs)

                with patch.object(toolhead, "drip_move", side_effect=x_trigger):
                    gcode.run_script_from_command("KVH_OBSERVE_X EXTENSION=10")
                assert len(x_seeks) == 2 and x_seeks[0] < parked[0] < x_seeks[1]
                assert toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"] == "y"
                assert toolhead.get_position() == parked
            if not printer.is_shutdown():
                gcode.run_script_from_command("M112")
            if live:
                del printer._artsy_y_observation
            finish(printer, gcode)
            return
        if scenario == "artsy-adaptive-session":
            policy = observer.adaptive_policy(printer, 12.5, 1.)
            profile = observer.adaptive_profile(printer, policy)
            assert profile["ceiling"] == 251.
            first_budget, second_budget = profile["first_budget"], profile["opposite_cap"]
            assert (first_budget, second_budget) == (251., 251.)
            native_drip = toolhead.drip_move

            def make_observation(first_shortfall, second_shortfall, *, miss_second=False):
                shortfalls = iter((first_shortfall, second_shortfall))

                def inject_trigger(target, *args, **kwargs):
                    # Fake where an endpoint reports hit. Native file-output
                    # still generates steps, captures counters and runs cleanup.
                    target = list(target)
                    start = toolhead.get_position(homing_ref=kwargs["homing_ref"])[1]
                    shortfall = next(shortfalls)
                    target[1] += -shortfall if target[1] > start else shortfall
                    return native_drip(target, *args, **kwargs)

                report = {}
                endstop, _ = toolhead.get_kinematics().rails[1].get_endstops()[0]
                native_home_wait = endstop.home_wait
                legs = iter((False, miss_second))

                def inject_home_wait(*args):
                    result = native_home_wait(*args)
                    return 0. if next(legs) else result

                with (patch.object(toolhead, "drip_move", side_effect=inject_trigger),
                      patch.object(endstop, "home_wait", side_effect=inject_home_wait)):
                    observer.observe_pair(printer, token, report, first_budget, second_budget,
                                          adaptive=policy)
                verify_closed(report)
                return report

            report = make_observation(10., 4.)
            assert report["outcome"] == "pair_observed" and report["limit_coincident"] is False
            assert report["inward_from_first_trigger"] == 5.
            assert report["calculated_opposite_allowance"] == 246.
            assert report["commanded_span"] == 247.
            assert report["commanded_halt_span"] <= policy.ceiling
            assert report["final_release"]["start"] == report["legs"][1]["halt"]
            assert report["final_release"]["commanded_xy"] == [0., 5.]
            suspect = make_observation(.05, 0.)
            assert suspect["outcome"] == "suspect_trigger" and len(suspect["legs"]) == 1
            near = suspect["legs"][0]
            assert abs(near["trigger_margin"] - .05) < 1.e-9
            assert near["limit_guard"] >= .25
            near_opposite = make_observation(10., .05)
            assert near_opposite["outcome"] == "pair_observed" and near_opposite["limit_coincident"]
            assert "final_release" not in near_opposite
            missed = make_observation(10., 0., miss_second=True)
            assert missed["outcome"] == "no_trigger" and missed["stage"] == "second"
            assert missed["commanded_halt_span"] == policy.ceiling
            assert "final_release" not in missed
            endstop, _ = toolhead.get_kinematics().rails[1].get_endstops()[0]
            home_wait = endstop.home_wait

            def no_hit(*args):
                home_wait(*args)
                return 0.

            missing = {}
            with patch.object(endstop, "home_wait", side_effect=no_hit):
                observer.observe_pair(printer, token, missing, first_budget, second_budget,
                                      adaptive=policy)
            assert missing["outcome"] == "no_trigger" and len(missing["legs"]) == 1
            verify_closed(missing)
            del printer._artsy_y_observation
            gcode.run_script_from_command("M112")
            finish(printer, gcode)
            return

        negative = {"direction": -1, "uart": []}
        observer.observe(printer, token, negative, 80.)
        verify_closed(negative)
        assert negative["outcome"] == "trigger", negative
        assert negative["commanded_halt_xy"] == [0., -80.], negative
        assert negative["current_before"] == negative["current_after"]

        z_before = enables.lookup_enable("stepper_z").is_motor_enabled()
        observer.release_xy(printer)
        assert not any(enables.lookup_enable(name).is_motor_enabled() for name in observer.MOTORS)
        assert enables.lookup_enable("stepper_z").is_motor_enabled() == z_before

        pair = {}
        observer.observe_pair(printer, token, pair, 119.25, 233.5)
        verify_closed(pair)
        assert pair["outcome"] == "pair_observed" and not pair["reference_accepted"], pair
        assert len(paired_references) == 1 and paired_references[0].seek_count == 2
        first, second = pair["legs"]
        assert first["halt"] == pair["release"]["start"]
        assert pair["release"]["end"] == second["start"]
        assert first["commanded_halt_xy"] == [0., 119.25], first
        assert second["commanded_halt_xy"] == [0., -233.5], second
        assert pair["release"]["commanded_xy"] == [0., -5.]
        assert pair["final_release"]["start"] == second["halt"]
        assert pair["final_release"]["commanded_xy"] == [0., 5.]
        assert abs(pair["commanded_span"] - 238.5) < 1.e-9, pair
        assert abs(pair["span_error"]) < 1.e-9
        assert all(leg["current_before"] == leg["current_after"] for leg in pair["legs"])
        assert enables.lookup_enable("stepper_z").is_motor_enabled() == z_before

        observer.release_xy(printer)
        endstop, _ = toolhead.get_kinematics().rails[1].get_endstops()[0]
        native_wait = endstop.home_wait

        def missing_trigger(*args):
            native_wait(*args)
            return 0.

        incomplete = {}
        with patch.object(endstop, "home_wait", side_effect=missing_trigger):
            observer.observe_pair(printer, token, incomplete, 80., 233.5)
        verify_closed(incomplete)
        assert incomplete["outcome"] == "no_trigger" and incomplete["stage"] == "first"
        assert len(incomplete["legs"]) == 1 and "release" not in incomplete
        assert len(paired_references) == 2 and paired_references[-1].seek_count == 1

        # A discontinuous release receipt must be detected BEFORE the second
        # native endstop is armed, not just after the opposite move.
        observer.release_xy(printer)
        native_release = observer._release_pair

        def discontinuous_release(*args):
            result = native_release(*args)
            result["end"]["stepper_x"] += 1
            return result

        rejected = {}
        with (patch.object(observer, "_release_pair", side_effect=discontinuous_release),
              patch.object(endstop, "home_start", wraps=endstop.home_start) as arm):
            expect_error(printer, "Counter continuity lost before opposite seek",
                         lambda: observer.observe_pair(printer, token, rejected, 80., 233.5))
        assert arm.call_count == 1, arm.call_count
        assert not rejected["safe_to_rollback"] and rejected["stage"] == "second"
        assert rejected["y_untrusted"] and toolhead._homing_reference is None
        assert len(paired_references) == 3 and paired_references[-1].seek_count == 1

    del printer._artsy_y_observation
    gcode.run_script_from_command("M112")
    finish(printer, gcode)
