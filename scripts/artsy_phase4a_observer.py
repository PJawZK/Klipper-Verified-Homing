"""Single-use Artsy Y+ observation, loaded only by the detached trial."""

import json
import logging
import sys
from pathlib import Path

BUDGET = 119.25
SPEED = 75.
CURRENT = 0.7
THRESHOLD = 130
MOTORS = {"stepper_x", "stepper_y"}
ENDPOINT = "kvh/observe_artsy_y"


def prepare_current(driver, move, report):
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
    vsense, irun, ihold = helper._calc_current(CURRENT, helper.req_hold_current)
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


def prepare_motor_enable(printer, drivers, move):
    # Native first-step activation normally schedules a TMC callback that
    # can call wait_moves(). Drain those callbacks with an empty motion queue.
    enables = printer.lookup_object("stepper_enable")
    reactor = printer.get_reactor()
    deadline = move.preparation_deadline()
    pending = object()
    for motor, driver in drivers.items():
        line = enables.lookup_enable(motor)
        if not line.is_motor_enabled():
            enables.motor_debug_enable(motor, True)
        helper = driver.get_status.__self__
        completion = getattr(helper, "_artsy_enable_completion", None)
        if (completion is None or completion.wait(deadline, pending) is pending
                or reactor.monotonic() >= deadline or printer.is_shutdown()
                or not line.is_motor_enabled() or helper.mcu_phase_offset is None):
            raise printer.command_error(f"Native {motor} enable did not complete")


def observe(printer, capability, report):
    from extras.homing import HomingMove
    from extras.tmc2209 import TMC2209
    from mcu import MCU_endstop, MCU_trsync
    from verified_homing import xy_displacement

    report["safe_to_rollback"] = True  # Admission below is read-only.
    toolhead = printer.lookup_object("toolhead")
    kin = toolhead.get_kinematics()
    if (kin.__class__.__module__ != "kinematics.corexy" or toolhead.mcu.is_fileoutput()
            or printer.get_state_message()[1] != "ready"
            or toolhead.max_velocity < SPEED or not 0 < toolhead.max_accel <= 50000):
        raise printer.command_error("Unexpected Artsy motion settings")
    rail = kin.rails[1]
    info = rail.get_homing_info()
    endstops = rail.get_endstops()
    if (not info.positive_dir or info.speed != SPEED or info.retract_dist != 0
            or rail.get_range() != (0., 238.5) or info.position_endstop != 238.5
            or len(endstops) != 1 or not isinstance(endstops[0][0], MCU_endstop)):
        raise printer.command_error("Unexpected Artsy Y endstop settings")
    endstop, name = endstops[0]
    motors = {s.get_name(): s for s in endstop.get_steppers()}
    if (set(motors) != MOTORS or endstop.get_mcu() is not toolhead.mcu
            or any(s.get_mcu() is not toolhead.mcu for s in motors.values())):
        raise printer.command_error("Unexpected Artsy Y endstop participants")
    drivers = {motor: printer.lookup_object("tmc2209 " + motor) for motor in sorted(motors)}
    if any(not isinstance(d, TMC2209) or d.fields.get_field("sgthrs") != THRESHOLD
           for d in drivers.values()):
        raise printer.command_error("Unexpected Artsy StallGuard settings")

    def provenance():
        return {name: motor.get_counter_provenance() for name, motor in motors.items()}

    start_y = toolhead.get_position()[1]
    report["safe_to_rollback"] = False
    ref = toolhead.begin_homing_reference(1, (start_y, start_y + BUDGET), observation=capability)
    move = None
    before = None
    native_completed = False
    try:
        move = HomingMove(printer, endstops, homing_ref=ref)
        prepare_motor_enable(printer, drivers, move)
        toolhead.check_homing_reference(ref)
        report["motor_enable"] = "native_callbacks_completed"
        report["counter_provenance_before"] = before = provenance()
        report["current_before"] = {
            motor: [d.get_status()[key] for key in ("run_current", "hold_current")]
            for motor, d in drivers.items()}
        report["current_applied"] = {}
        try:
            for motor, driver in drivers.items():
                report["current_applied"][motor] = prepare_current(driver, move, report["uart"])
            target = toolhead.get_position(homing_ref=ref)
            target[1] += BUDGET
            move.homing_move(target, SPEED, probe_pos=True, check_triggered=False)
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
        if not (0 < stopped[1] <= BUDGET + 1.e-9 and abs(stopped[0]) <= 1.e-9):
            raise printer.command_error("Observation halt counters outside the authorized travel")
        if name not in move.confirmed_triggers:
            raise printer.command_error("No trigger within the authorized travel")
        trigger = {sp.stepper_name: sp.trig_pos for sp in move.stepper_positions}
        travel = xy_displacement(kin, distances, start, trigger)
        if not (0 < travel[1] <= stopped[1] and abs(travel[0]) <= 1.e-9):
            raise printer.command_error("Observation trigger counters outside the authorized travel")
        report["commanded_overrun_xy"] = xy_displacement(kin, distances, trigger, halt)
    finally:
        try:
            toolhead.finish_homing_reference(ref)
        finally:
            if move is not None:
                report.update(
                    start={sp.stepper_name: sp.start_pos for sp in move.stepper_positions},
                    halt={sp.stepper_name: sp.halt_pos for sp in move.stepper_positions},
                    trigger={sp.stepper_name: sp.trig_pos for sp in move.stepper_positions}
                    if name in getattr(move, "confirmed_triggers", ()) else None,
                    mcu_stop=endstop._dispatch.stop_results,
                    homing_uart=getattr(move, "driver_cleanup_results", []),
                    counter_provenance_after=provenance())
        stop = report["mcu_stop"]
        confirmed_reasons = (MCU_trsync.REASON_ENDSTOP_HIT, MCU_trsync.REASON_HOST_REQUEST,
                             MCU_trsync.REASON_PAST_END_TIME)
        report["current_after"] = {
            motor: [d.get_status()[key] for key in ("run_current", "hold_current")]
            for motor, d in drivers.items()}
        y_untrusted = "y" not in toolhead.get_status(printer.get_reactor().monotonic())["homed_axes"]
        report["y_untrusted"] = y_untrusted
        report["safe_to_rollback"] = (
            native_completed and not printer.is_shutdown() and y_untrusted
            and before == report["counter_provenance_after"]
            and report["current_before"] == report["current_after"]
            and len(stop) == 1 and stop[0][0] == toolhead.mcu.get_name()
            and stop[0][1] in confirmed_reasons and stop[0][2] is None)
    if not report["safe_to_rollback"]:
        raise printer.command_error("Native stop, driver restoration or Y invalidation unconfirmed")


def install(printer):
    capability = printer._artsy_y_observation = object()
    consumed = False

    def request(web_request):
        nonlocal consumed
        if consumed:
            raise printer.command_error("Artsy observation already consumed")
        consumed = True
        report = {"axis": "y", "direction": 1, "budget": BUDGET, "speed": SPEED,
                  "requested_run_current": CURRENT, "configured_sgthrs": THRESHOLD,
                  "reference_accepted": False, "uart": [], "pass": False}
        try:
            observe(printer, capability, report)
            report["pass"] = True
        except Exception as error:
            report["error"] = str(error)
            if not report.get("safe_to_rollback"):
                printer.invoke_shutdown("Artsy Y+ observation failed")
            logging.exception("Artsy Y+ observation failed")
        finally:
            logging.info("Artsy Y+ observation: %s", json.dumps(report, sort_keys=True))
        web_request.send(report)

    printer.lookup_object("webhooks").register_endpoint(ENDPOINT, request)


def main():
    # Keep the real Klippy path in argv for the supervisor's process fence.
    del sys.argv[0]
    sys.path[:0] = [str(Path(__file__).parent), str(Path(sys.argv[0]).parent)]
    import klippy

    class ObservationPrinter(klippy.Printer):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            if self.get_start_args()["start_reason"] != "startup":
                raise RuntimeError("The Artsy observer cannot restart")
            install(self)

    klippy.Printer = ObservationPrinter
    klippy.main()


if __name__ == "__main__":
    main()
