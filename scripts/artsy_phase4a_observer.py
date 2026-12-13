"""Artsy directional observations, loaded only by the trial or development session."""

import hmac
import json
import logging
import math
import os
import sys
from pathlib import Path

BUDGET = 119.25
# Proposed experimental ceilings, not physical containment measurements.
# Independent Y- uses the same maximum as Y+. The opposite pair leg
# requires its own explicitly selected ceiling and prior Y- observation.
PAIR_BUDGET = 238.5
RELEASE_DISTANCE = 5.
RELEASE_SPEED = 20.
TRAVERSE_SPEED = 20.
RELEASE_SETTLE = 1.
SPEED = 75.
CURRENT = 0.7
THRESHOLD = 130
MOTORS = {"stepper_x", "stepper_y"}
ENDPOINT = "kvh/observe_artsy_y"
ENDPOINT_NEGATIVE = "kvh/observe_artsy_y_negative"
ENDPOINT_PAIR = "kvh/observe_artsy_y_pair"
ENDPOINT_ADAPTIVE = "kvh/observe_artsy_y_adaptive"
ENDPOINT_VERIFY_Y = "kvh/verify_artsy_y"
ENDPOINT_X_ACCEPT = "kvh/accept_artsy_x"
ENDPOINT_Z_HANDOFF = "kvh/home_artsy_z"
ENDPOINT_COLD_START = "kvh/check_artsy_cold_start"
ENDPOINT_X_FIRST = "kvh/observe_artsy_x_first"
ENDPOINT_ADAPTIVE_CONFIG = "kvh/artsy_adaptive_config"
LIMIT_GUARD = 0.25
ARTSY_X_Y_CORRIDOR = (59., 176.)
ARTSY_X_CLEAR = -14.
ARTSY_Y_PARK = 118.5


def prepare_current(driver, move, report, requested=CURRENT):
    # Reuse the native TMC2209 current calculation, preserving requested hold.
    helper = driver.get_status.__self__.current_helper
    uart = driver.mcu_tmc
    fields = uart.get_fields()
    deadline = move.preparation_deadline()
    shadow_chop = fields.registers["CHOPCONF"]
    chop = uart.read_homing_register("CHOPCONF", deadline)
    if chop is None or fields.get_field("vsense", chop) != fields.get_field("vsense"):
        raise ValueError("TMC2209 VSENSE does not match the host state")
    hold_run = fields.registers["IHOLD_IRUN"]  # TMC2209 write-only shadow.
    vsense, irun, ihold = helper._calc_current(requested, helper.req_hold_current)
    mask = fields.all_fields["CHOPCONF"]["vsense"]
    prepared = {
        "CHOPCONF": fields.set_field("vsense", vsense, chop),
        "IHOLD_IRUN": fields.set_field("ihold", ihold,
                                      fields.set_field("irun", irun, hold_run)),
    }
    fields.registers.update(CHOPCONF=chop, IHOLD_IRUN=hold_run)
    attempt = []

    def write(phase, reg, value, until):
        outcome = "unconfirmed"
        try:
            outcome = uart.write_homing_register(
                reg, value, until, mask if reg == "CHOPCONF" else 0)
            if outcome != ("readback_verified" if reg == "CHOPCONF" else "write_acknowledged"):
                raise ValueError("Unexpected live UART confirmation")
        finally:
            report.append((helper.name, phase, reg, outcome))

    def restore():
        failed = None
        original = {"CHOPCONF": chop, "IHOLD_IRUN": hold_run}
        for reg in reversed(attempt):
            try:
                write("restore", reg, original[reg], move.cleanup_deadline())
            except Exception as error:
                failed = error
            finally:
                fields.registers[reg] = shadow_chop if reg == "CHOPCONF" else hold_run
        if failed is not None:
            raise failed

    move.add_cleanup(restore)
    for reg, original in (("CHOPCONF", chop), ("IHOLD_IRUN", hold_run)):
        if prepared[reg] != original or reg == "IHOLD_IRUN":
            attempt.append(reg)
            write("prepare", reg, prepared[reg], deadline)
        fields.registers[reg] = prepared[reg]
    return helper.get_current()[:2]


def prepare_motor_enable(printer, drivers, move, *, allow_enable=True):
    # Native first-step activation normally schedules a TMC callback that
    # can call wait_moves(). Drain those callbacks with an empty motion queue.
    enables = printer.lookup_object("stepper_enable")
    reactor = printer.get_reactor()
    deadline = move.preparation_deadline()
    pending = object()
    for motor, driver in drivers.items():
        line = enables.lookup_enable(motor)
        if not line.is_motor_enabled():
            if not allow_enable:
                raise printer.command_error("XY motor disabled between combined seeks")
            enables.motor_debug_enable(motor, True)
        helper = driver.get_status.__self__
        completion = getattr(helper, "_artsy_enable_completion", None)
        if (completion is None or completion.wait(deadline, pending) is pending
                or reactor.monotonic() >= deadline or printer.is_shutdown()
                or not line.is_motor_enabled() or helper.mcu_phase_offset is None):
            raise printer.command_error(f"Native {motor} enable did not complete")


def _is_live_host(toolhead):
    return not toolhead.mcu.is_fileoutput()


def observation_context(printer, direction, budget, paired=False, *, adaptive=None, fixture=False, axis=1, native=False):
    from extras.tmc2209 import TMC2209
    from mcu import MCU_endstop

    if (type(direction) is not int or direction not in (-1, 1)
            or ((direction < 0 or paired)
                and not (native or getattr(printer, "_artsy_dev_session", False)))):
        raise printer.command_error("Unsupported Artsy observation direction or mode")
    toolhead = printer.lookup_object("toolhead")
    if fixture and not native and (not toolhead.mcu.is_fileoutput() or printer.get_start_args().get("apiserver")):
        raise printer.command_error("Y verification requires isolated file output")
    kin = toolhead.get_kinematics()
    if (kin.__class__.__module__ != "kinematics.corexy" or (not native and not fixture and not _is_live_host(toolhead))
            or printer.get_state_message()[1] != "ready"
            or not 0 < toolhead.max_accel
            or (not native and toolhead.max_accel > 50000)):
        raise printer.command_error("Unexpected Artsy motion settings")
    rail = kin.rails[axis]
    info = rail.get_homing_info()
    endstops = rail.get_endstops()
    lo, hi = rail.get_range()
    speed = info.speed if adaptive is not None else SPEED
    if ((not native and (info.positive_dir != (axis == 1) or speed > SPEED))
            or not math.isfinite(speed) or not 0 < speed
            or toolhead.max_velocity < speed or (not native and info.retract_dist != 0)
            or info.position_endstop != (hi if info.positive_dir else lo)
            or (adaptive is None and (info.speed != SPEED or (lo, hi) != (0., 238.5)))
            or (adaptive is not None and (lo, hi) != (adaptive.low, adaptive.high))
            or len(endstops) != 1 or not isinstance(endstops[0][0], MCU_endstop)):
        raise printer.command_error("Unexpected Artsy axis endstop settings")
    endstop, name = endstops[0]
    if native:
        settings = printer.lookup_object("configfile").get_status(
            printer.get_reactor().monotonic())["settings"]
        pin = settings["stepper_" + "xy"[axis]]["endstop_pin"]
        parsed = printer.lookup_object("pins").parse_pin(pin)
        from extras.tmc import TMCVirtualPinHelper
        virtual = parsed["chip"]
        if (not isinstance(virtual, TMCVirtualPinHelper)
                or parsed["pin"] != "virtual_endstop" or virtual.mcu_endstop is not endstop
                or not virtual.bounded_uart):
            raise printer.command_error("Verified homing requires a bounded TMC virtual endstop")
    motors = {s.get_name(): s for s in endstop.get_steppers()}
    if (set(motors) != MOTORS or endstop.get_mcu() is not toolhead.mcu
            or any(s.get_mcu() is not toolhead.mcu for s in motors.values())):
        raise printer.command_error("Unexpected Artsy axis endstop participants")
    ceiling = (adaptive.ceiling if adaptive is not None else
               PAIR_BUDGET if paired and direction < 0 else BUDGET)
    if not math.isfinite(budget) or not max(s.get_step_dist() for s in motors.values()) <= budget <= ceiling:
        raise printer.command_error("Search distance outside the authorized directional envelope")
    drivers = {motor: printer.lookup_object("tmc2209 " + motor) for motor in sorted(motors)}
    if any(not isinstance(d, TMC2209) or (adaptive is None and d.fields.get_field("sgthrs") != THRESHOLD)
           for d in drivers.values()):
        raise printer.command_error("Unexpected Artsy StallGuard settings")
    return toolhead, kin, rail, endstop, name, motors, drivers


def _assert_pair_start(printer, toolhead, ref, motors, expected_start, expected_provenance):
    toolhead.check_homing_reference(ref)
    toolhead.flush_step_generation()
    enables = printer.lookup_object("stepper_enable")
    if not all(enables.lookup_enable(name).is_motor_enabled() for name in motors):
        raise printer.command_error("XY motor disabled before opposite seek")
    provenance = {name: motor.get_counter_provenance() for name, motor in motors.items()}
    counters = {name: motor.get_mcu_position() for name, motor in motors.items()}
    if provenance != expected_provenance or counters != expected_start:
        raise printer.command_error("Counter continuity lost before opposite seek")


def observe(printer, capability, report, budget=BUDGET, *, ref=None,
            expected_start=None, expected_provenance=None, adaptive=None, axis=1, native=False,
            native_current=None):
    from extras.homing import HomingMove
    from mcu import MCU_trsync
    from verified_homing import xy_displacement

    own_reference = ref is None
    direction = report.setdefault("direction", 1)
    if not own_reference:
        axis = 0 if getattr(ref, "axis", 1) == 0 else 1
    other = 1 - axis
    first_direction = getattr(ref, "observation_direction", None)
    if type(first_direction) is not int:
        first_direction = (1 if ref.rail.get_homing_info().positive_dir else -1) if native else (1 if axis == 1 else -1)
    opposite_leg = not own_reference and direction != first_direction
    report["safe_to_rollback"] = own_reference  # Admission below is read-only.
    report["leg_confirmed"] = False
    kwargs = {} if adaptive is None else {"adaptive": adaptive}
    toolhead, kin, rail, endstop, name, motors, drivers = observation_context(
        printer, direction, budget, paired=not own_reference,
        fixture=getattr(ref, "verification_pair", False)
        and printer.lookup_object("toolhead").mcu.is_fileoutput(), **({"native": True} if native else {}), **kwargs,
        **({"axis": axis} if axis == 0 else {}))
    info = rail.get_homing_info()
    speed = SPEED if adaptive is None else info.speed
    if native and opposite_leg:
        speed = info.second_homing_speed
    if adaptive is not None:
        report["speed"] = speed
        report["configured_sgthrs"] = {name: d.fields.get_field("sgthrs") for name, d in drivers.items()}
    endstops = rail.get_endstops()
    if not own_reference:
        toolhead.check_homing_reference(ref)
        if not ((ref.observation_only and ref.observation_pair)
                or getattr(ref, "verification_pair", False)):
            raise printer.command_error("Shared reference is not an Artsy observation pair")
    if opposite_leg and (expected_start is None or expected_provenance is None):
        raise printer.command_error("Opposite seek requires release counter evidence")
    if expected_start is not None and not own_reference:
        _assert_pair_start(printer, toolhead, ref, motors, expected_start, expected_provenance)

    def provenance():
        return {name: motor.get_counter_provenance() for name, motor in motors.items()}

    report["safe_to_rollback"] = False
    if own_reference:
        start_pos = toolhead.get_position()[axis]
        limits = tuple(sorted((start_pos, start_pos + direction * budget)))
        kwargs = {"observation": capability}
        if direction < 0:
            kwargs["observation_direction"] = direction
        ref = toolhead.begin_homing_reference(axis, limits, **kwargs)
    move = None
    before = None
    native_completed = False
    try:
        move = HomingMove(printer, endstops, homing_ref=ref)
        if native:
            move.verified_errors = report.setdefault("errors", [])
            report["phase"] = "motor enable"
        if expected_start is not None:
            if own_reference:
                _assert_pair_start(printer, toolhead, ref, motors, expected_start, expected_provenance)
            prepare_motor_enable(printer, drivers, move, allow_enable=False)
        else:
            prepare_motor_enable(printer, drivers, move)
        toolhead.check_homing_reference(ref)
        report["motor_enable"] = "native_callbacks_completed"
        report["counter_provenance_before"] = before = provenance()
        report["current_before"] = {
            motor: [d.get_status()[key] for key in ("run_current", "hold_current")]
            for motor, d in drivers.items()}
        report["phase"] = "current preparation"
        report["current_applied"] = {}
        try:
            for motor, driver in drivers.items():
                if native and native_current is None:
                    report["current_applied"][motor] = report["current_before"][motor]
                elif native:
                    report["current_applied"][motor] = prepare_current(
                        driver, move, report["uart"], native_current)
                else:
                    report["current_applied"][motor] = prepare_current(driver, move, report["uart"])
            if expected_start is not None:
                # Do not arm a continuation after a counter/enable change
                # during driver preparation. Cleanup still restores current.
                _assert_pair_start(printer, toolhead, ref, motors, expected_start, expected_provenance)
                report["pair_start_verified"] = True
            target = toolhead.get_position(homing_ref=ref)
            target[axis] += direction * budget
            report["phase"] = "seek"
            move.homing_move(target, speed, probe_pos=True,
                             check_triggered=getattr(ref, "verification_pair", False))
            native_completed = True
        finally:
            # Native HomingMove can reject before entering its cleanup scope.
            move._finish_cleanup()
        if before != provenance():
            raise printer.command_error("Counter provenance changed during observation")
        distances = {name: motor.get_step_dist() for name, motor in motors.items()}
        start = {sp.stepper_name: sp.start_pos for sp in move.stepper_positions}
        halt = {sp.stepper_name: sp.halt_pos for sp in move.stepper_positions}
        stopped = xy_displacement(kin, distances, start, halt)
        report["commanded_halt_xy"] = stopped
        quantization = max(distances.values())
        signed_halt = direction * stopped[axis]
        if not (0 <= signed_halt <= budget + 1.e-9 and abs(stopped[other]) <= 1.e-9):
            raise printer.command_error("Observation halt counters outside the authorized travel")
        if name not in move.confirmed_triggers:
            if budget - signed_halt > quantization + 1.e-9:
                raise printer.command_error("No trigger and commanded halt short of the search limit")
            outcome = "no_trigger"
        else:
            trigger = {sp.stepper_name: sp.trig_pos for sp in move.stepper_positions}
            travel = xy_displacement(kin, distances, start, trigger)
            if travel[axis] == 0 and abs(travel[other]) <= 1.e-9:
                report["outcome"] = "premature_trigger"
                raise printer.command_error("Trigger registered before commanded axis travel")
            if not (0 < direction * travel[axis] <= signed_halt and abs(travel[other]) <= 1.e-9):
                raise printer.command_error("Observation trigger counters outside the authorized travel")
            report["commanded_overrun_xy"] = xy_displacement(kin, distances, trigger, halt)
            if adaptive is not None:
                trigger_distance = direction * travel[axis]
                guard = max(LIMIT_GUARD, speed * speed / (2 * toolhead.max_accel) + quantization)
                report.update(trigger_distance=trigger_distance,
                              trigger_margin=budget - trigger_distance,
                              limit_guard=guard,
                              limit_coincident=adaptive.limit_coincident(budget, trigger_distance, guard))
            outcome = "trigger"
    finally:
        try:
            if own_reference:
                toolhead.finish_homing_reference(ref)
        finally:
            if move is not None:
                report.update(
                    start={sp.stepper_name: sp.start_pos for sp in move.stepper_positions},
                    halt={sp.stepper_name: sp.halt_pos for sp in move.stepper_positions},
                    trigger={sp.stepper_name: sp.trig_pos for sp in move.stepper_positions}
                    if name in getattr(move, "confirmed_triggers", ()) else None,
                    mcu_stop=list(endstop._dispatch.stop_results),
                    homing_uart=getattr(move, "driver_cleanup_results", []),
                    counter_provenance_after=provenance())
        stop = report.get("mcu_stop", ())
        confirmed_reasons = (MCU_trsync.REASON_ENDSTOP_HIT, MCU_trsync.REASON_HOST_REQUEST,
                             MCU_trsync.REASON_PAST_END_TIME)
        report["current_after"] = {
            motor: [d.get_status()[key] for key in ("run_current", "hold_current")]
            for motor, d in drivers.items()}
        y_untrusted = "xy"[axis] not in toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"]
        report["y_untrusted" if axis == 1 else "x_untrusted"] = y_untrusted
        report["leg_confirmed"] = (
            native_completed and not printer.is_shutdown() and y_untrusted
            and before == report["counter_provenance_after"]
            and report["current_before"] == report["current_after"]
            and len(stop) == 1 and stop[0][0] == toolhead.mcu.get_name()
            and stop[0][1] in confirmed_reasons and stop[0][2] is None)
        report["safe_to_rollback"] = own_reference and report["leg_confirmed"]
    if not report["leg_confirmed"]:
        raise printer.command_error("Native stop, driver restoration or Y invalidation unconfirmed")

    report["outcome"] = outcome


def _release_pair(printer, ref, leg, motors, kin, distances,
                  profile=(RELEASE_DISTANCE, RELEASE_SPEED, RELEASE_SETTLE)):
    """Use one private reference and keep motor counters continuous."""
    from verified_homing import xy_displacement

    distance, speed, settle = profile
    toolhead = printer.lookup_object("toolhead")
    enables = printer.lookup_object("stepper_enable")

    def sample():
        toolhead.check_homing_reference(ref)
        toolhead.flush_step_generation()
        if not all(enables.lookup_enable(name).is_motor_enabled() for name in motors):
            raise printer.command_error("XY enable state changed during combined observation")
        provenance = {name: motor.get_counter_provenance() for name, motor in motors.items()}
        if provenance != leg["counter_provenance_after"]:
            raise printer.command_error("Counter provenance changed during release")
        return {name: motor.get_mcu_position() for name, motor in motors.items()}

    axis = 0 if getattr(ref, "axis", 1) == 0 else 1
    other = 1 - axis
    direction = leg["direction"]
    tail = leg["commanded_overrun_xy"]
    if abs(tail[other]) > 1.e-9 or not 0 <= direction * tail[axis] < distance:
        raise printer.command_error("Stop overrun exceeds the inward release allowance")
    start = sample()
    if start != leg["halt"]:
        raise printer.command_error("Counter continuity lost before release")
    ref.observation_release_authorized = True
    toolhead.release_homing_reference(ref, -direction * distance, distance,
                                      speed=speed)
    toolhead.wait_moves()
    toolhead.dwell(settle)
    toolhead.wait_moves()
    end = sample()
    delta = xy_displacement(kin, distances, start, end)
    quantization = max(distances.values())
    if (abs(delta[other]) > 1.e-9 or not 0 < -direction * delta[axis] <= distance + 1.e-9
            or distance + direction * delta[axis] > quantization + 1.e-9
            or direction * (tail[axis] + delta[axis]) >= 0):
        raise printer.command_error("Commanded release outside the reviewed inward movement")
    return {"start": start, "end": end, "commanded_xy": delta,
            "speed": speed, "settle_seconds": settle}


def observe_pair(printer, capability, report, first_budget, second_budget, *, adaptive=None,
                 verification=None, previous=None, publish=False, axis=1, park=None, first_direction=None,
                 native=False, native_current=None, learning=False, native_release=None):
    """Observe both endpoints, with optional verified publication."""
    from mcu import MCU_trsync
    from verified_homing import released_position, xy_displacement

    if learning and (not native or publish or verification is None):
        raise printer.command_error("Calibration requires an admitted native observation")
    if axis == 0:
        isolated = verification is not None and printer.lookup_object("toolhead").mcu.is_fileoutput()
        attended = (park is not None and capability is not None
                    and capability is getattr(printer, "_artsy_x_observation", None))
        live_acceptance = (verification is not None and park is not None and publish
                           and getattr(printer, "_kvh_x_acceptance_active", False))
        if not (native or isolated or attended or live_acceptance) or (not isolated and first_direction is not None):
            raise printer.command_error("Experimental X requires an admitted observation-only scope")
    elif axis != 1:
        raise printer.command_error("Unsupported observation axis")
    release_profile = native_release if native else (RELEASE_DISTANCE, RELEASE_SPEED, RELEASE_SETTLE)
    distance, release_speed, _ = release_profile
    if native:
        rail = printer.lookup_object("toolhead").get_kinematics().rails[axis]
        direction = 1 if rail.get_homing_info().positive_dir else -1
    else:
        direction = (1 if axis == 1 else -1) if first_direction is None else first_direction
    other = 1 - axis
    report["safe_to_rollback"] = True
    kwargs = {} if adaptive is None else {"adaptive": adaptive}
    if native:
        kwargs["native"] = True
    fixture = verification is not None and printer.lookup_object("toolhead").mcu.is_fileoutput()
    toolhead, kin, rail, _, _, motors, _ = observation_context(
        printer, direction, first_budget, paired=True, fixture=fixture,
        **kwargs, **({"axis": axis} if axis == 0 else {}))
    observation_context(printer, -direction, second_budget, paired=True, fixture=fixture,
                        **kwargs, **({"axis": axis} if axis == 0 else {}))
    distances = {name: motor.get_step_dist() for name, motor in motors.items()}
    lo, hi = rail.get_range()
    report.update(expected_span=hi - lo, legs=[], reference_accepted=False,
                  release_distance=distance, release_speed=release_speed)
    origin = toolhead.get_position()[axis]
    report["safe_to_rollback"] = False
    admission = (dict(observation=capability, observation_direction=direction, observation_pair=True)
                 if verification is None else dict(verification=verification))
    if first_direction is not None:
        admission["verification_direction"] = first_direction
    limits = sorted((origin + direction * first_budget,
                     origin - direction * (distance + second_budget)))
    ref = toolhead.begin_homing_reference(axis, tuple(limits), **admission)
    completed = False
    try:
        first = {"direction": direction, "budget": first_budget, "uart": []}
        report["legs"].append(first)
        report["stage"] = "first"
        continuity = dict(zip(("expected_start", "expected_provenance"), park)) if park is not None else {}
        if previous is not None:
            continuity = {
                "expected_start": previous["final_release"]["end"],
                "expected_provenance": previous["legs"][-1]["counter_provenance_after"],
            }
        driver_args = {"native_current": native_current} if native else {}
        observe(printer, capability, first, first_budget, ref=ref, **continuity, **kwargs, **driver_args)
        if continuity and (first["start"] != continuity["expected_start"]
                                     or first["counter_provenance_after"] != continuity["expected_provenance"]):
            raise printer.command_error("Counter continuity lost at the start of the first seek")
        if not first["leg_confirmed"]:
            raise printer.command_error("First seek stop or cleanup unconfirmed")
        if first["outcome"] == "no_trigger":
            report["outcome"] = "no_trigger"
            completed = True
            return
        if first["outcome"] != "trigger" or first["mcu_stop"][0][1] != MCU_trsync.REASON_ENDSTOP_HIT:
            raise printer.command_error("First seek has no confirmed native endpoint trigger")
        if adaptive is not None and first.get("limit_coincident") is not False:
            report["outcome"] = "suspect_trigger"
            completed = True
            return
        report["stage"] = "release"
        release = report["release"] = _release_pair(printer, ref, first, motors, kin, distances, release_profile)
        if adaptive is not None:
            inward = -direction * (first["commanded_overrun_xy"][axis] + release["commanded_xy"][axis])
            # Round down to the coarsest motor step to avoid rounding beyond the hard envelope.
            step = max(distances.values())
            allowance = adaptive.opposite_budget(inward)
            report["calculated_opposite_allowance"] = allowance
            second_budget = math.floor(min(allowance, second_budget) / step) * step
            if second_budget < step:
                raise printer.command_error("No usable opposite search allowance after release")
            report.update(second_budget=second_budget, inward_from_first_trigger=inward)
        second = {"direction": -direction, "budget": second_budget, "uart": []}
        report["legs"].append(second)
        report["stage"] = "second"
        observe(printer, capability, second, second_budget, ref=ref,
                expected_start=release["end"],
                expected_provenance=first["counter_provenance_after"],
                **kwargs, **driver_args)
        if (not second["leg_confirmed"] or not second.get("pair_start_verified")
                or second["start"] != release["end"]
                or second["counter_provenance_before"] != first["counter_provenance_after"]
                or second["counter_provenance_after"] != first["counter_provenance_after"]):
            raise printer.command_error("Counter continuity or stop lost in opposite seek")
        if adaptive is not None:
            halted = xy_displacement(kin, distances, first["trigger"], second["halt"])
            halt_segments = (first["commanded_overrun_xy"], release["commanded_xy"],
                             second["commanded_halt_xy"])
            if (abs(halted[other]) > 1.e-9 or not 0 < -direction * halted[axis] <= adaptive.ceiling + 1.e-9
                    or any(abs(sum(segment[i] for segment in halt_segments) - halted[i]) > 1.e-8
                           for i in range(2))):
                raise printer.command_error("Combined halt outside the verified adaptive envelope")
            report["commanded_halt_span"] = -direction * halted[axis]
        if second["outcome"] == "no_trigger":
            report["outcome"] = "no_trigger"
            completed = True
            return
        if second["outcome"] != "trigger" or second["mcu_stop"][0][1] != MCU_trsync.REASON_ENDSTOP_HIT:
            raise printer.command_error("Opposite seek has no confirmed native endpoint trigger")
        span = xy_displacement(kin, distances, first["trigger"], second["trigger"])
        approach = xy_displacement(kin, distances, second["start"], second["trigger"])
        segments = (first["commanded_overrun_xy"], release["commanded_xy"], approach)
        if (abs(span[other]) > 1.e-9 or direction * span[axis] >= 0
                or any(abs(sum(segment[i] for segment in segments) - span[i]) > 1.e-8
                       for i in range(2))):
            raise printer.command_error("Combined commanded displacement is inconsistent")
        report.update(trigger_to_trigger_xy=span, commanded_span=-direction * span[axis],
                      span_error=-direction * span[axis] - report["expected_span"])
        if adaptive is not None:
            report["limit_coincident"] = second.get("limit_coincident") is not False
        if not report.get("limit_coincident"):
            report["stage"] = "final_release"
            report["final_release"] = _release_pair(printer, ref, second, motors, kin, distances, release_profile)
        report.update(outcome="pair_observed", stage="complete")
        completed = True
        if verification is not None and not learning and (axis == 1 or publish or adaptive.learned is not None):
            if native:
                report["stage"] = "comparison"
            measured = report["commanded_span"]
            verdict = adaptive.assess(measured, complete=True, cleanup_confirmed=True,
                                      limit_coincident=report["limit_coincident"])
            if verdict != "consistent":
                raise printer.command_error("Commanded span does not match the saved reference")
            if previous is not None and abs(measured - previous["commanded_span"]) > adaptive.tolerance + 1.e-9:
                raise printer.command_error("Verification runs disagree")
            if publish:
                # The configured positive endstop anchors the frame. The observed
                # span and final signed displacement locate the held position.
                from_trigger = xy_displacement(kin, distances, second["trigger"],
                                               report["final_release"]["end"])
                if abs(from_trigger[other]) > 1.e-9:
                    raise printer.command_error("Invalid final release accounting")
                info = rail.get_homing_info()
                if native:
                    report["stage"] = "publication"
                position = released_position(
                    adaptive, info.position_endstop, 1 if info.positive_dir else -1,
                    second["direction"], measured, from_trigger[axis], require_working_fit=native or axis == 0,
                    step_distance=min(distances.values()) if native else 0.)
                toolhead.finish_homing_reference(ref, position)
                report.update(reference_accepted=True, **{f"accepted_{'xy'[axis]}": position})
    finally:
        if not report["reference_accepted"] and (verification is None or not ref.closing):
            toolhead.finish_homing_reference(ref)
        untrusted = "xy"[axis] not in toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"]
        report["y_untrusted" if axis == 1 else "x_untrusted"] = untrusted
        report["safe_to_rollback"] = (
            completed and not printer.is_shutdown()
            and untrusted != report["reference_accepted"])
        if completed and not report["safe_to_rollback"] and sys.exc_info()[0] is None:
            raise printer.command_error("Combined reference closure unconfirmed")


def verify_pairs(printer, policy, profile, capability, reports, *, double_check, between_runs,
             axis=1, first_direction=None):
    previous = None
    count = 2 if double_check else 1
    for run in range(count):
        if previous is not None:
            between_runs()
        report = {}
        reports.append(report)
        observe_pair(printer, None, report, profile["first_budget"], profile["opposite_cap"],
                     adaptive=policy, verification=capability, previous=previous,
                     publish=run == count - 1, axis=axis, first_direction=first_direction)
        if report["outcome"] != "pair_observed" or not report["safe_to_rollback"]:
            raise printer.command_error("Y verification did not complete")
        previous = report
    return report[f"accepted_{'xy'[axis]}"]


def wait_between_live_runs(printer):
    reactor = printer.get_reactor()
    deadline = reactor.monotonic() + 4.
    while True:
        now = reactor.monotonic()
        sd = printer.lookup_object("virtual_sdcard")
        stats = printer.lookup_object("print_stats").get_status(now)
        if (printer.is_shutdown() or sd.is_active() or sd.current_file is not None
                or stats["state"] not in {"standby", "complete", "cancelled", "error"}):
            raise printer.command_error("Candidate is no longer idle between Y runs")
        state = printer.lookup_object("idle_timeout").get_status(now)["state"]
        if state in {"Ready", "Idle"}:
            return
        if state != "Printing" or now >= deadline:
            raise printer.command_error("Klipper did not settle between Y runs")
        reactor.pause(min(deadline, now + .25))


def traverse_verified_y(printer, capability, policy, run, target, *, via_gcode=False):
    from verified_homing import xy_displacement

    wait_between_live_runs(printer)
    toolhead, kin, _, _, _, motors, _ = observation_context(
        printer, 1, policy.ceiling, paired=True, adaptive=policy,
        fixture=printer.lookup_object("toolhead").mcu.is_fileoutput())
    enables = printer.lookup_object("stepper_enable")
    expected = run["legs"][-1]["counter_provenance_after"]

    def capture():
        toolhead.flush_step_generation()
        if (printer.is_shutdown()
                or not all(enables.lookup_enable(name).is_motor_enabled() for name in motors)
                or {name: motor.get_counter_provenance() for name, motor in motors.items()} != expected):
            raise printer.command_error("Verified Y traverse lost motor or counter continuity")
        return {name: motor.get_mcu_position() for name, motor in motors.items()}

    start = capture()
    position = toolhead.get_position()
    if start != run["final_release"]["end"] or position[1] != run["accepted_y"]:
        raise printer.command_error("Verified Y traverse start differs from the accepted release")
    speed = min(TRAVERSE_SPEED, kin.rails[1].get_homing_info().speed)
    toolhead.move_verified_y(capability, target, speed, via_gcode=via_gcode)
    end = capture()
    distances = {name: motor.get_step_dist() for name, motor in motors.items()}
    xy = xy_displacement(kin, distances, start, end)
    if (xy[1] <= 0. or abs(xy[0]) > 1.e-9
            or abs(xy[1] - (target - position[1])) > max(distances.values()) + 1.e-9):
        raise printer.command_error("Verified Y traverse command counters differ from target")
    return {"start_y": position[1], "target_y": target, "speed": speed,
            "commanded_xy": xy, "start": start, "end": end}


def install_fixture_y_verification(printer, policy, *, double_check=False, experimental_x=False,
                                   x_policy=None):
    """Register a dedicated command only on the isolated acceptance fixture."""
    toolhead = printer.lookup_object("toolhead")
    if (not toolhead.mcu.is_fileoutput() or printer.get_start_args().get("apiserver")
            or policy.learned is None):
        raise printer.command_error("Y acceptance requires isolated file output and a saved reference")
    capability = printer._artsy_y_verification = object()
    verified_y = False

    def check_idle(gcmd):
        sd = printer.lookup_object("virtual_sdcard", None)
        if (printer.is_shutdown() or printer._kvh_command_active
                or (sd is not None and (sd.is_active() or sd.current_file is not None))):
            raise gcmd.error("Verified homing requires an idle host")
        toolhead.wait_moves()

    def verify(gcmd):
        nonlocal verified_y
        check_idle(gcmd)
        verified_y = False
        profile = adaptive_profile(printer, policy, fixture=True)
        reports = []
        printer._kvh_command_active = True
        try:
            position = verify_pairs(printer, policy, profile, capability, reports,
                                double_check=double_check, between_runs=toolhead.wait_moves)
        except Exception:
            if reports and not reports[-1].get("safe_to_rollback"):
                printer.invoke_shutdown("Verified Y cleanup unconfirmed")
            raise
        finally:
            printer._kvh_command_active = False
        verified_y = True
        gcmd.respond_info(f"Verified Y position {position:.6f}")

    def observe_x(gcmd):
        from verified_homing import AdaptiveSpan

        check_idle(gcmd)
        status = toolhead.get_status(printer.get_reactor().monotonic())
        ymin, ymax = ARTSY_X_Y_CORRIDOR
        if not verified_y or "y" not in status["homed_axes"] or not ymin < status["position"][1] < ymax:
            raise gcmd.error("Artsy X requires verified Y inside the Y59–176 corridor")
        lo, hi = toolhead.get_kinematics().rails[0].get_range()
        x_policy = AdaptiveSpan(lo, hi, gcmd.get_float("EXTENSION", minval=0.), 0.)
        report = {"axis": "x"}
        printer._kvh_command_active = True
        try:
            observe_pair(printer, None, report, x_policy.ceiling, x_policy.ceiling,
                         adaptive=x_policy, verification=capability, axis=0)
            if (report["outcome"] != "pair_observed" or not report["safe_to_rollback"]
                    or report["limit_coincident"]):
                raise gcmd.error("Experimental X did not confirm both endpoints")
        except Exception:
            if not report.get("safe_to_rollback", True):
                printer.invoke_shutdown("Experimental X cleanup unconfirmed")
            raise
        finally:
            printer._kvh_command_active = False
            logging.info("Experimental X observation: %s", json.dumps(report, sort_keys=True))
        gcmd.respond_info(f"Observed X commanded span {report['commanded_span']:.6f}. X remains untrusted.")

    def verify_xy(gcmd):
        from verified_homing import VerificationError, released_position

        check_idle(gcmd)
        start = gcmd.get("START").lower()
        if start not in {"clear", "corridor"}:
            raise gcmd.error("Establish a clear-X or in-corridor start before verified XY")
        yrail, xrail = (toolhead.get_kinematics().rails[index] for index in (1, 0))
        if not yrail.get_range()[0] < ARTSY_Y_PARK < yrail.get_range()[1]:
            raise gcmd.error("Artsy Y park is outside the configured rail")
        x_clear = (x_policy.low + x_policy.high) / 2.
        if x_clear <= ARTSY_X_CLEAR:
            raise gcmd.error("The configured X range has no clear park")
        try:
            # Check the learned envelope before any seek. The live captured
            # span and release are checked again before publication.
            released_position(x_policy, xrail.get_homing_info().position_endstop, -1,
                              -1, x_policy.learned, RELEASE_DISTANCE, require_working_fit=True)
        except VerificationError as error:
            raise gcmd.error(str(error)) from error

        def run_x(direction):
            profile = adaptive_profile(printer, x_policy, fixture=True, axis=0)
            reports = []
            printer._kvh_command_active = True
            try:
                verify_pairs(printer, x_policy, profile, capability, reports, axis=0,
                         first_direction=direction, double_check=double_check,
                         between_runs=toolhead.wait_moves)
            except Exception:
                if reports and not reports[-1].get("safe_to_rollback"):
                    printer.invoke_shutdown("Verified X cleanup unconfirmed")
                raise
            finally:
                printer._kvh_command_active = False

        if start == "corridor":
            run_x(1)
            toolhead.manual_move((x_clear,), TRAVERSE_SPEED)
            toolhead.wait_moves()
            if toolhead.get_position()[0] <= ARTSY_X_CLEAR:
                raise gcmd.error("X could not establish the clear region")
            verify(gcmd)
        else:
            verify(gcmd)
            toolhead.manual_move((None, ARTSY_Y_PARK), TRAVERSE_SPEED)
            toolhead.wait_moves()
            if toolhead.get_position()[1] != ARTSY_Y_PARK:
                raise gcmd.error("Y corridor park could not be confirmed")
            run_x(-1)
        status = toolhead.get_status(printer.get_reactor().monotonic())
        if not {"x", "y"} <= set(status["homed_axes"]):
            raise gcmd.error("Verified XY did not retain both homed axes")
        x, y = status["position"][:2]
        gcmd.respond_info(f"Verified XY complete. X={x:.6f} Y={y:.6f}")

    printer._kvh_command_active = False
    gcode = printer.lookup_object("gcode")
    gcode.register_command("KVH_VERIFY_Y", verify)
    if experimental_x:
        gcode.register_command("KVH_OBSERVE_X", observe_x)
    if x_policy is not None and x_policy.learned is not None:
        gcode.register_command("KVH_VERIFY_XY", verify_xy)


def release_xy(printer):
    from mcu import RetryAsyncCommand

    toolhead = printer.lookup_object("toolhead")
    if toolhead._homing_reference is not None or printer.is_shutdown():
        raise printer.command_error("XY release requires idle development motion")
    sd = printer.lookup_object("virtual_sdcard", None)
    if sd is not None and (sd.is_active() or sd.current_file is not None):
        raise printer.command_error("XY release requires no queued or active print")
    toolhead.wait_moves()
    enables = printer.lookup_object("stepper_enable")
    lines = {name: enables.lookup_enable(name) for name in sorted(MOTORS)}
    if not all(line.has_dedicated_enable() for line in lines.values()):
        raise printer.command_error("XY release requires dedicated XY enable pins")
    reactor = printer.get_reactor()
    deadline = reactor.monotonic() + RetryAsyncCommand.TIMEOUT_TIME
    pending = object()
    print_time = toolhead.get_last_move_time()
    completions = []
    helpers = {name: printer.lookup_object("tmc2209 " + name).get_status.__self__
               for name in lines}
    for name, line in lines.items():
        if line.is_motor_enabled():
            line.motor_disable(print_time)
            helper = helpers[name]
            callback = getattr(helper, "_artsy_enable_completion", None)
            if callback is None:
                raise printer.command_error(f"{name} disable callback not scheduled")
            completions.append(callback)
    for callback in completions:
        if callback.wait(deadline, pending) is pending:
            raise printer.command_error("XY disable callback timed out")
    toolhead.wait_moves()
    if (reactor.monotonic() >= deadline or printer.is_shutdown()
            or any(line.is_motor_enabled() for line in lines.values())):
        raise printer.command_error("XY release could not be confirmed")
    # Hand repositioning can change the motor phase relative to the counters.
    for helper in helpers.values():
        helper.mcu_phase_offset = None


def adaptive_policy(printer, extension, tolerance, learned=None, *, axis=1):
    """Read parsed rail values for the selected axis."""
    from verified_homing import AdaptiveSpan
    if not getattr(printer, "_artsy_dev_session", False):
        raise printer.command_error("Adaptive observation requires attended development")
    rail = printer.lookup_object("toolhead").get_kinematics().rails[axis]
    lo, hi = rail.get_range()
    return AdaptiveSpan(lo, hi, extension, tolerance, learned)


def adaptive_profile(printer, policy, *, fixture=False, axis=1):
    first_budget = opposite_cap = policy.ceiling
    toolhead, _, rail, _, _, motors, drivers = observation_context(
        printer, 1 if axis == 1 else -1, first_budget, paired=True,
        adaptive=policy, fixture=fixture, axis=axis)
    info = rail.get_homing_info()
    return {
        "low": policy.low, "high": policy.high, "ceiling": policy.ceiling,
        "extension": policy.extension, "tolerance": policy.tolerance,
        "first_budget": first_budget, "opposite_cap": opposite_cap,
        "mechanical_profile": {
            "axis": "xy"[axis], "direction": 1 if info.positive_dir else -1,
            "speed": info.speed, "accel": toolhead.max_accel,
            "motor_step_distances": {name: motor.get_step_dist() for name, motor in motors.items()},
            "motor_directions": {name: list(motor.get_dir_inverted()) for name, motor in motors.items()},
            "sgthrs": {name: driver.fields.get_field("sgthrs") for name, driver in drivers.items()},
            "sense_resistors": {name: driver.get_status.__self__.current_helper.sense_resistor
                                for name, driver in drivers.items()},
            "requested_run_current": CURRENT, "release_distance": RELEASE_DISTANCE,
            "release_speed": RELEASE_SPEED, "release_settle": RELEASE_SETTLE,
        },
    }


def home_z_after_xy(printer, xy_report):
    """Run the reviewed Artsy Z-only override with the probe inboard."""
    from greenlet import getcurrent
    from verified_homing import xy_displacement

    toolhead = printer.lookup_object("toolhead")
    gcode = printer.lookup_object("gcode")
    override = printer.lookup_object("homing_override")
    probe = printer.lookup_object("probe")
    mesh = printer.lookup_object("bed_mesh")
    move = printer.lookup_object("gcode_move")
    kin = toolhead.get_kinematics()
    now = printer.get_reactor().monotonic
    error = printer.command_error
    with gcode.get_mutex():
        start = toolhead.get_position()
        settings = printer.lookup_object("configfile").get_status(now())["settings"]
        mesh_settings = settings["bed_mesh"]
        probe_x, probe_y, _ = probe.get_offsets()
        center_x, center_y = mesh_settings["zero_reference_position"]
        target_x = center_x - probe_x
        bed_min, bed_max = mesh_settings["mesh_min"], mesh_settings["mesh_max"]
        x_min, x_max = kin.rails[0].get_range()
        if (printer.is_shutdown() or toolhead.get_status(now())["homed_axes"] != "xy"
                or start[:2] != [xy_report["accepted_x"], ARTSY_Y_PARK]
                or not ARTSY_X_CLEAR < target_x < start[0] <= x_max
                or not x_min < target_x or start[1] + probe_y != center_y
                or not bed_min[0] < target_x < center_x < bed_max[0]
                or not bed_min[1] < center_y < bed_max[1]
                or override.axes != "XYZ" or override.start_pos != [None, None, 0.]
                or override.in_script or mesh.get_status(now())["profile_name"]
                or move.homing_position[2] != 0. or move.speed_factor != 1. / 60.
                or settings["stepper_z"]["endstop_pin"] != "probe:z_virtual_endstop"
                or kin.rails[2].get_endstops()[0][0] is not probe.mcu_probe):
            raise error("Artsy Z handoff settings or accepted XY state differ from the reviewed path")
        gcmd = gcode.create_gcode_command("G28", "G28 Z", {"Z": ""})
        context = override.template.create_template_context()
        context.update(params=gcmd.get_command_parameters(), rawparams=gcmd.get_raw_command_parameters())
        rendered = [line.partition(";")[0].strip() for line in override.template.render(context).splitlines()
                    if not line.lstrip().startswith("#")]
        if [line for line in rendered if line] != ["BED_MESH_CLEAR", "G90", "G0 Z15 F600", "G28 Z"]:
            raise error("Artsy Z-only override differs from the reviewed lift and probe sequence")

        motors = {s.get_name(): s for s in kin.get_steppers() if s.get_name() in MOTORS}
        enables = printer.lookup_object("stepper_enable")
        expected = xy_report["legs"][-1]["counter_provenance_after"]

        def capture():
            toolhead.flush_step_generation()
            if (printer.is_shutdown()
                    or set(motors) != MOTORS
                    or not all(enables.lookup_enable(name).is_motor_enabled() for name in motors)
                    or {name: motor.get_counter_provenance() for name, motor in motors.items()} != expected):
                raise error("Artsy Z handoff lost XY motor or counter continuity")
            return {name: motor.get_mcu_position() for name, motor in motors.items()}

        counters = capture()
        if counters != xy_report["final_release"]["end"]:
            raise error("Artsy Z handoff no longer starts at the accepted X release")
        target = [target_x, *start[1:]]
        toolhead._verified_y_gcode_target = (target, TRAVERSE_SPEED)
        try:
            toolhead.manual_move(target, TRAVERSE_SPEED)
            toolhead.wait_moves()
        finally:
            toolhead._verified_y_gcode_target = None
        parked = capture()
        distances = {name: motor.get_step_dist() for name, motor in motors.items()}
        dx, dy = xy_displacement(kin, distances, counters, parked)
        if (toolhead.get_position() != target or abs(dy) > 1.e-9
                or abs(dx - (target_x - start[0])) > max(distances.values()) + 1.e-9):
            raise error("Artsy nozzle park counters differ from the inboard target")

        # Only the owning reactor greenlet may dispatch this fixed nested script.
        # The outer call supplies Z explicitly. The override's nested G28 reaches
        # the stock handler, including its configured retract and probe callbacks.
        logging.info("Artsy Z handoff parked nozzle at X%.6f Y%.6f; starting native Z override",
                     target_x, start[1])
        owner = getcurrent()
        commands = iter(("BED_MESH_CLEAR", "G90", "G0", "G28"))
        next_command = next(commands)

        def admit(command):
            nonlocal next_command
            if getcurrent() is not owner or printer.is_shutdown():
                return False
            if command is None or command == "":
                return True
            if command != next_command:
                return False
            next_command = next(commands, None)
            return True

        printer._kvh_trial_z_dispatch = admit
        try:
            override.cmd_G28(gcmd)
        finally:
            printer._kvh_trial_z_dispatch = None
        toolhead.wait_moves()
        status = toolhead.get_status(now())
        if (next_command is not None or capture() != parked or status["homed_axes"] != "xyz"
                or list(status["position"][:2]) != target[:2]
                or not math.isfinite(status["position"][2])):
            raise error("Artsy native Z homing or final XYZ state is unconfirmed")
        return {"safe_to_rollback": True, "homed_axes": status["homed_axes"],
                "position": list(status["position"][:3]), "probe_xy": [center_x, center_y],
                "park_commanded_xy": [dx, dy], "xy_counters_before_z": parked,
                "xy_counter_provenance": expected}


def check_cold_start(printer, xyz):
    """Run only the reviewed already-homed branch of the installed START_PRINT."""
    from greenlet import getcurrent

    toolhead = printer.lookup_object("toolhead")
    gcode = printer.lookup_object("gcode")
    macro = printer.lookup_object("gcode_macro START_PRINT")
    mesh = printer.lookup_object("bed_mesh")
    sd = printer.lookup_object("virtual_sdcard")
    now = printer.get_reactor().monotonic
    error = printer.command_error

    with gcode.get_mutex():
        start = toolhead.get_position()
        if (printer.is_shutdown() or sd.is_active()
                or toolhead.get_status(now())["homed_axes"] != "xyz" or start[:3] != xyz
                or mesh.get_mesh() is not None
                or "default" not in mesh.get_status(now())["profiles"]):
            raise error("Cold START_PRINT requires the fresh XYZ handoff and a saved default mesh")
        # Keep template rendering side effects limited to informational messages.
        context = macro.template.create_template_context()
        for name in ("action_emergency_stop", "action_call_remote_method"):
            context.pop(name, None)
        context.update(params={}, rawparams="")
        if macro.variables:
            raise error("START_PRINT has unexpected macro variables")
        rendered = macro.template.render(context)
        commands = ("CLEAR_PAUSE", 'BED_MESH_PROFILE LOAD="default"')
        if tuple(line.partition(";")[0].strip() for line in rendered.splitlines()
                 if line.partition(";")[0].strip()) != commands:
            raise error("START_PRINT rendered outside the reviewed cold branch")

        owner = getcurrent()
        pending = iter(("CLEAR_PAUSE", "BED_MESH_PROFILE"))
        next_command = next(pending)

        def admit(command):
            nonlocal next_command
            if getcurrent() is not owner or printer.is_shutdown():
                return False
            if command == "":
                return True
            if command is None or command != next_command:
                return False
            next_command = next(pending, None)
            return True

        # The existing narrow dispatch hook admits just these two native commands.
        # Internal motion remains fenced (admit(None) is always false here).
        printer._kvh_trial_z_dispatch = admit
        try:
            gcode.run_script_from_command("\n".join(commands))
        finally:
            printer._kvh_trial_z_dispatch = None

        if (next_command is not None or printer.is_shutdown() or sd.is_active()
                or toolhead.get_status(now())["homed_axes"] != "xyz"
                or toolhead.get_position() != start or mesh.get_status(now())["profile_name"] != "default"
                or printer.lookup_object("pause_resume").get_status(now())["is_paused"]):
            raise error("Cold START_PRINT did not preserve XYZ and load the default mesh")
        return {"homed_axes": "xyz", "position": start[:3], "mesh": "default", "cold_start_pass": True}


def install(printer, development=False, acceptance_key="", x_acceptance=False):
    capability = printer._artsy_y_observation = object()
    printer._artsy_dev_session = development
    available = True
    healthy = False
    negative_observed = False

    def request(web_request, direction=1):
        nonlocal available, healthy, negative_observed
        if not available or printer.is_shutdown():
            raise printer.command_error("Artsy observation unavailable or already consumed")
        budget = web_request.get_float("budget", BUDGET) if development else BUDGET
        available = healthy = False
        report = {"axis": "y", "direction": direction, "budget": budget, "speed": SPEED,
                  "requested_run_current": CURRENT, "configured_sgthrs": THRESHOLD,
                  "reference_accepted": False, "uart": [], "pass": False}
        try:
            observe(printer, capability, report, budget)
            report["pass"] = report["outcome"] == "trigger"
            if direction < 0 and report["pass"]:
                negative_observed = True
            healthy = True
            available = development
            if not development and not report["pass"]:
                report["error"] = "No trigger within the authorized travel"
        except Exception as error:
            report.setdefault("outcome", "failure")
            report["error"] = str(error)
            if not report.get("safe_to_rollback"):
                printer.invoke_shutdown("Artsy directional observation failed")
            logging.exception("Artsy directional observation failed")
        finally:
            logging.info("Artsy Y%s observation: %s", "+" if direction > 0 else "-",
                         json.dumps(report, sort_keys=True))
        web_request.send(report)

    def request_pair(web_request):
        nonlocal available, healthy
        if not available or not negative_observed or printer.is_shutdown():
            raise printer.command_error("Combined observation requires a healthy independent Y- trigger")
        first_budget = web_request.get_float("first_budget")
        second_budget = web_request.get_float("second_budget")
        available = healthy = False
        report = {"axis": "y", "kind": "bidirectional", "first_budget": first_budget,
                  "second_budget": second_budget, "reference_accepted": False,
                  "speed": SPEED, "requested_run_current": CURRENT,
                  "configured_sgthrs": THRESHOLD, "pass": False}
        try:
            observe_pair(printer, capability, report, first_budget, second_budget)
            report["pass"] = report["outcome"] == "pair_observed"
            available = healthy = report["pass"]
        except Exception as error:
            report.setdefault("outcome", "failure")
            report["error"] = str(error)
            if not report.get("safe_to_rollback"):
                printer.invoke_shutdown("Artsy combined observation failed")
            logging.exception("Artsy combined observation failed")
        finally:
            logging.info("Artsy combined observation: %s", json.dumps(report, sort_keys=True))
        web_request.send(report)

    def adaptive_config(web_request):
        axis_name = web_request.get_str("axis", "y")
        if axis_name not in {"x", "y"}:
            raise printer.command_error("Unsupported adaptive axis")
        axis = "xy".index(axis_name)
        policy = adaptive_policy(printer, web_request.get_float("extension"),
                                 web_request.get_float("tolerance"), axis=axis)
        web_request.send(adaptive_profile(printer, policy, axis=axis))

    def adaptive_request(web_request):
        nonlocal available, healthy
        if not available or printer.is_shutdown():
            raise printer.command_error("Adaptive observation unavailable")
        extension = web_request.get_float("extension")
        tolerance = web_request.get_float("tolerance")
        policy = adaptive_policy(printer, extension, tolerance)
        profile = adaptive_profile(printer, policy)
        if web_request.get_dict("profile") != profile:
            raise printer.command_error("Active settings changed after owner preview")
        available = healthy = False
        report = {"axis": "y", "kind": "adaptive", "profile": profile,
                  "first_budget": profile["first_budget"], "second_budget": profile["opposite_cap"],
                  "reference_accepted": False, "pass": False}
        try:
            observe_pair(printer, capability, report, profile["first_budget"],
                         profile["opposite_cap"], adaptive=policy)
            report["pass"] = report["outcome"] == "pair_observed" and not report.get("limit_coincident")
            available = healthy = (report.get("safe_to_rollback") is True
                                   and (report["pass"] or report["outcome"] == "no_trigger"))
        except Exception as error:
            report.setdefault("outcome", "failure")
            report["error"] = str(error)
            if not report.get("safe_to_rollback"):
                printer.invoke_shutdown("Artsy adaptive observation failed")
            logging.exception("Artsy adaptive observation failed")
        finally:
            logging.info("Artsy adaptive observation: %s", json.dumps(report, sort_keys=True))
        web_request.send(report)

    # Only the authenticated supervisor endpoint can supply pending arguments.
    pending_normal_y = None
    x_park = None
    xy_acceptance = None
    xyz_acceptance = None

    def normal_y(gcmd):
        nonlocal pending_normal_y
        if pending_normal_y is None or not getattr(printer, "_kvh_trial_dispatch", False):
            raise gcmd.error("Verified Y trial command unavailable")
        policy, profile, count, reports, output = pending_normal_y
        pending_normal_y = None
        toolhead = printer.lookup_object("toolhead")
        printer._kvh_command_active = True
        try:
            output["accepted_y"] = verify_pairs(
                printer, policy, profile, printer._artsy_y_verification,
                reports, double_check=count == 2, between_runs=toolhead.wait_moves)
        finally:
            printer._kvh_command_active = False

    def accept_y(web_request):
        nonlocal available, healthy, pending_normal_y, x_park
        if (not available or printer.is_shutdown()
                or not hmac.compare_digest(web_request.get_str("key"), acceptance_key)):
            raise printer.command_error("Y coordinate acceptance unavailable")
        policy = adaptive_policy(printer, web_request.get_float("extension"),
                                 web_request.get_float("tolerance"), web_request.get_float("learned"))
        profile = adaptive_profile(printer, policy)
        if web_request.get_dict("profile") != profile:
            raise printer.command_error("Active settings changed after owner preview")
        count = web_request.get_int("count")
        if count not in (1, 2):
            raise printer.command_error("Invalid Y verification run count")
        target = web_request.get("target_y", None, types=(int, float))
        via_gcode = web_request.get("normal_gcode", False, types=(bool,))
        if via_gcode and target != ARTSY_Y_PARK:
            raise printer.command_error("Normal G-code trial requires the Artsy corridor park target")
        if target is not None and not policy.low < target < policy.high:
            raise printer.command_error("Traverse target must be inside the Y working range")
        available = healthy = False
        reports = []
        response = {"runs": reports, "reference_accepted": False}
        try:
            if via_gcode:
                gcode = printer.lookup_object("gcode")
                output = {}
                with gcode.get_mutex():
                    pending_normal_y = policy, profile, count, reports, output
                    printer._kvh_trial_dispatch = True
                    try:
                        gcode.run_script_from_command("KVH_VERIFY_Y")
                    finally:
                        pending_normal_y = None
                        printer._kvh_trial_dispatch = False
                position = output["accepted_y"]
                response["normal_gcode"] = True
            else:
                position = verify_pairs(printer, policy, profile, printer._artsy_y_verification,
                                    reports, double_check=count == 2,
                                    between_runs=lambda: wait_between_live_runs(printer))
            response.update(reference_accepted=True, accepted_y=position)
            if target is not None:
                if target <= position:
                    raise printer.command_error("Traverse target must be ahead of the accepted position")
                response["traverse"] = traverse_verified_y(
                    printer, printer._artsy_y_verification, policy, reports[-1], target, via_gcode=via_gcode)
        except Exception as error:
            response["error"] = str(error)
        response["safe_to_rollback"] = bool(reports and reports[-1].get("safe_to_rollback")
                                            and not printer.is_shutdown())
        if target is not None and response["reference_accepted"] and "traverse" not in response:
            response["safe_to_rollback"] = False
        if not response["safe_to_rollback"]:
            printer.invoke_shutdown("Artsy Y acceptance or traverse completion unconfirmed")
        if via_gcode and response["safe_to_rollback"] and "traverse" in response:
            x_park = (response["traverse"]["end"], reports[-1]["legs"][-1]["counter_provenance_after"])
        logging.info("Artsy Y acceptance: %s", json.dumps(response, sort_keys=True))
        web_request.send(response)

    def first_x(web_request):
        from verified_homing import AdaptiveSpan

        nonlocal x_park
        if (x_park is None or printer.is_shutdown()
                or not hmac.compare_digest(web_request.get_str("key"), acceptance_key)):
            raise printer.command_error("X observation requires a verified Y corridor park")
        toolhead = printer.lookup_object("toolhead")
        status = toolhead.get_status(printer.get_reactor().monotonic())
        ymin, ymax = ARTSY_X_Y_CORRIDOR
        if status["homed_axes"] != "y" or not ymin < status["position"][1] < ymax:
            raise printer.command_error("Verified Y is outside the X corridor")
        lo, hi = toolhead.get_kinematics().rails[0].get_range()
        budget = web_request.get_float("budget")
        opposite = web_request.get("opposite_budget", None, types=(int, float))
        extension = web_request.get("extension", None, types=(int, float))
        commissioning = web_request.get("commissioning", False, types=(bool,))
        policy = AdaptiveSpan(lo, hi, 0. if extension is None else extension, 0.)
        if extension is not None and (budget != policy.ceiling or opposite != policy.ceiling):
            raise printer.command_error("Adaptive X budgets differ from the active authorized span")
        observation_context(printer, -1, budget, adaptive=policy, axis=0)
        if opposite is not None:
            observation_context(printer, 1, opposite, adaptive=policy, axis=0)
        if commissioning and extension is None:
            raise printer.command_error("X commissioning requires an adaptive search allowance")
        park = x_park
        x_park = None
        report = {"axis": "x", "direction": -1, "budget": budget, "uart": [],
                  "park_y": status["position"][1], "reference_accepted": False}
        try:
            if opposite is None:
                observe(printer, printer._artsy_x_observation, report, budget, adaptive=policy,
                        axis=0, expected_start=park[0], expected_provenance=park[1])
            else:
                # The X+ ceiling starts after release. Include that inward
                # travel in the overall trigger-to-halt envelope.
                pair_policy = (AdaptiveSpan(lo, hi, RELEASE_DISTANCE, 0.)
                               if extension is None else policy)
                if extension is not None:
                    report["search_extension"] = extension
                report["opposite_ceiling"] = opposite
                observe_pair(printer, printer._artsy_x_observation, report, budget, opposite,
                             adaptive=pair_policy, axis=0, park=park)
            final = toolhead.get_status(printer.get_reactor().monotonic())
            report["y_retained"] = (final["homed_axes"] == "y" and final["position"][1] == report["park_y"])
            report["safe_to_rollback"] = report["safe_to_rollback"] and report["y_retained"]
        except Exception as error:
            report["error"] = str(error)
        if not report.get("safe_to_rollback"):
            printer.invoke_shutdown("Artsy X endpoint observation cleanup unconfirmed")
        if (commissioning and report.get("safe_to_rollback") and report.get("outcome") == "pair_observed"
                and report.get("limit_coincident") is False and "final_release" in report):
            x_park = (report["final_release"]["end"], report["legs"][-1]["counter_provenance_after"])
        logging.info("Artsy X endpoint observation: %s", json.dumps(report, sort_keys=True))
        web_request.send(report)

    def accept_x(web_request):
        from verified_homing import released_position

        nonlocal x_park, xy_acceptance
        if (x_park is None or printer.is_shutdown()
                or not hmac.compare_digest(web_request.get_str("key"), acceptance_key)):
            raise printer.command_error("X acceptance requires a verified Y corridor park")
        toolhead = printer.lookup_object("toolhead")
        status = toolhead.get_status(printer.get_reactor().monotonic())
        if status["homed_axes"] != "y" or status["position"][1] != ARTSY_Y_PARK:
            raise printer.command_error("X acceptance requires Y at the confirmed corridor park")
        policy = adaptive_policy(printer, web_request.get_float("extension"),
                                 web_request.get_float("tolerance"), web_request.get_float("learned"), axis=0)
        profile = adaptive_profile(printer, policy, axis=0)
        if profile != web_request.get_dict("profile") or policy.high != web_request.get_float("x_max"):
            raise printer.command_error("Candidate X configuration differs from the approved proposal")
        released_position(policy, policy.low, -1, 1, policy.learned, -RELEASE_DISTANCE,
                          require_working_fit=True)
        park = x_park
        x_park = None
        report = {"axis": "x", "park_y": ARTSY_Y_PARK}
        printer._kvh_x_acceptance_active = True
        try:
            observe_pair(printer, None, report, policy.ceiling, policy.ceiling, adaptive=policy,
                         verification=printer._artsy_y_verification, publish=True, axis=0, park=park)
        except Exception as error:
            report["error"] = str(error)
        finally:
            printer._kvh_x_acceptance_active = False
        final = toolhead.get_status(printer.get_reactor().monotonic())
        report["homed_axes"] = final["homed_axes"]
        report["y_retained"] = ("y" in final["homed_axes"] and final["position"][1] == ARTSY_Y_PARK)
        report["safe_to_rollback"] = bool(report.get("safe_to_rollback") and report["y_retained"])
        if not report["safe_to_rollback"]:
            printer.invoke_shutdown("Artsy X acceptance completion unconfirmed")
        elif report.get("reference_accepted") and final["homed_axes"] == "xy":
            xy_acceptance = report
        web_request.send(report)

    def home_z(web_request):
        nonlocal xy_acceptance, xyz_acceptance
        if (xy_acceptance is None or printer.is_shutdown()
                or not hmac.compare_digest(web_request.get_str("key"), acceptance_key)):
            raise printer.command_error("Z handoff requires a fresh verified XY acceptance")
        accepted, xy_acceptance = xy_acceptance, None
        try:
            result = home_z_after_xy(printer, accepted)
        except Exception:
            logging.exception("Artsy native Z handoff failed")
            printer.invoke_shutdown("Artsy native Z handoff failed")
            raise
        xyz_acceptance = result["position"]
        web_request.send(result)

    def cold_start(web_request):
        nonlocal xyz_acceptance
        if (xyz_acceptance is None or printer.is_shutdown()
                or not hmac.compare_digest(web_request.get_str("key"), acceptance_key)):
            raise printer.command_error("Cold START_PRINT requires a fresh verified XYZ handoff")
        position, xyz_acceptance = xyz_acceptance, None
        web_request.send(check_cold_start(printer, position))

    def release(web_request):
        nonlocal available, healthy
        if not available or not healthy:
            raise printer.command_error("XY release requires a healthy completed observation")
        available = healthy = False
        try:
            release_xy(printer)
        except Exception:
            printer.invoke_shutdown("Artsy XY release unconfirmed")
            raise
        available = True
        web_request.send({"released": True})

    webhooks = printer.lookup_object("webhooks")
    webhooks.register_endpoint(ENDPOINT, request)
    if development:
        webhooks.register_endpoint("kvh/release_artsy_xy", release)
        webhooks.register_endpoint(ENDPOINT_NEGATIVE, lambda request_: request(request_, -1))
        webhooks.register_endpoint(ENDPOINT_PAIR, request_pair)
        webhooks.register_endpoint(ENDPOINT_ADAPTIVE_CONFIG, adaptive_config)
        webhooks.register_endpoint(ENDPOINT_ADAPTIVE, adaptive_request)
        if acceptance_key:
            printer._artsy_y_verification = object()
            printer._artsy_x_observation = object()
            webhooks.register_endpoint(ENDPOINT_VERIFY_Y, accept_y)
            webhooks.register_endpoint(ENDPOINT_X_FIRST, first_x)
            if x_acceptance:
                webhooks.register_endpoint(ENDPOINT_X_ACCEPT, accept_x)
                webhooks.register_endpoint(ENDPOINT_Z_HANDOFF, home_z)
                webhooks.register_endpoint(ENDPOINT_COLD_START, cold_start)
            printer.lookup_object("gcode").register_command("KVH_VERIFY_Y", normal_y)


def apply_candidate_x_limit(config, maximum):
    """Narrow the parsed main config after Klipper loads its autosave data."""
    rail = config.getsection("stepper_x")
    minimum = rail.getfloat("position_min", note_valid=False)
    anchor = rail.getfloat("position_endstop", note_valid=False)
    original_maximum = rail.getfloat("position_max", note_valid=False)
    if not minimum == anchor or not minimum < maximum < original_maximum:
        raise config.error("Candidate X limit must narrow the active negative-anchor rail")
    config.fileconfig.set("stepper_x", "position_max", repr(maximum))
    return config


def main():
    # Keep the real Klippy path in argv for the supervisor's process fence.
    del sys.argv[0]
    sys.path[:0] = [str(Path(__file__).parent), str(Path(sys.argv[0]).parent)]
    import klippy

    x_max = os.environ.get("KVH_ARTSY_X_MAX")
    if x_max is not None:
        import configfile

        if os.environ.get("KVH_ARTSY_SESSION") != "1" or not os.environ.get("KVH_ARTSY_ACCEPTANCE_KEY"):
            raise RuntimeError("Candidate X limit requires the authorized development session")
        maximum = float(x_max)
        read_main_config = configfile.PrinterConfig.read_main_config

        def read_candidate_config(config):
            return apply_candidate_x_limit(read_main_config(config), maximum)

        configfile.PrinterConfig.read_main_config = read_candidate_config

    class ObservationPrinter(klippy.Printer):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if self.get_start_args()["start_reason"] != "startup":
                raise RuntimeError("The Artsy observer cannot restart")
            install(self, development=os.environ.get("KVH_ARTSY_SESSION") == "1",
                    acceptance_key=os.environ.get("KVH_ARTSY_ACCEPTANCE_KEY", ""),
                    x_acceptance=x_max is not None)

    klippy.Printer = ObservationPrinter
    klippy.main()


if __name__ == "__main__":
    main()
