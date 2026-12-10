"""Opt-in observation entry point for the isolated Klippy file-output fixture."""

import json

from .verified_homing import xy_displacement


def register_observation(printer, envelopes):
    """Envelopes are trusted fixture inputs: lower, upper and search budget."""
    gcode = printer.lookup_object("gcode")

    def observe(command):
        from extras.homing import HomingMove

        toolhead = printer.lookup_object("toolhead")
        if not toolhead.mcu.is_fileoutput() or printer.get_start_args().get("apiserver"):
            raise command.error("Endpoint observation requires isolated file output")
        axis_name = command.get("AXIS").lower()
        if axis_name not in ("x", "y") or axis_name not in envelopes:
            raise command.error("No approved observation envelope for this axis")
        axis = "xy".index(axis_name)
        lo, hi, budget = envelopes[axis_name]
        if not 0 < budget <= hi - lo:
            raise command.error("Invalid observation budget")
        kin = toolhead.get_kinematics()
        rail = kin.rails[axis]
        info = rail.get_homing_info()
        direction = 1 if info.positive_dir else -1
        endstops = rail.get_endstops()
        if len(endstops) != 1:
            raise command.error("Observation requires one virtual endstop")
        endstop, _ = endstops[0]
        motors = {s.get_name(): s for s in endstop.get_steppers()}
        if set(motors) != {"stepper_x", "stepper_y"}:
            raise command.error("Observation requires both CoreXY motors")
        current = {}
        for motor_axis in "xy":
            driver = printer.lookup_object(f"tmc2209 stepper_{motor_axis}")
            status = driver.get_status()
            current[motor_axis] = [status["run_current"], status["hold_current"]]

        def provenance():
            return {name: motor.get_counter_provenance() for name, motor in motors.items()}

        ref = toolhead.begin_homing_reference(axis, (lo, hi))
        try:
            before = provenance()
            target = toolhead.get_position(homing_ref=ref)
            target[axis] += direction * budget
            move = HomingMove(printer, endstops, homing_ref=ref)
            move.homing_move(target, info.speed, probe_pos=True)
            after = provenance()
            if before != after:
                raise command.error("Observation counter provenance changed")
            start = {sp.stepper_name: sp.start_pos for sp in move.stepper_positions}
            trigger = {sp.stepper_name: sp.trig_pos for sp in move.stepper_positions}
            halt = {sp.stepper_name: sp.halt_pos for sp in move.stepper_positions}
            distances = {name: motor.get_step_dist() for name, motor in motors.items()}
            travel = xy_displacement(kin, distances, start, trigger)
            stopped = xy_displacement(kin, distances, start, halt)
            overrun = xy_displacement(kin, distances, trigger, halt)
            if (not 0 < direction * travel[axis] <= direction * stopped[axis] <= budget + 1.e-9
                    or any(abs(delta[1-axis]) > 1.e-9 for delta in (travel, stopped))):
                raise command.error("Observation counters outside the authorized travel")
        finally:
            toolhead.finish_homing_reference(ref)
        command.respond_info(json.dumps({
            "axis": axis_name, "direction": direction, "budget": budget,
            "runtime_run_hold_current": current, "start": start, "trigger": trigger, "halt": halt,
            "commanded_overrun_xy": overrun, "counter_provenance": after,
            "communication": "file_output", "cleanup": "host_completed",
            "mcu_stop": endstop._dispatch.stop_results,
            "driver_write_ack": "unavailable", "driver_readback": "unavailable",
            "driver_transactions": getattr(move, "driver_cleanup_results", []),
            "reference_accepted": False,
        }, sort_keys=True))

    gcode.register_command("KVH_OBSERVE_ENDPOINT", observe)
