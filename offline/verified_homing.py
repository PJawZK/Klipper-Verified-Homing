"""Offline verified homing model. This module has no Klipper command entry point."""

from dataclasses import dataclass
from math import isfinite


class VerificationError(Exception):
    """The simulated sequence could not accept an axis reference."""


@dataclass(frozen=True)
class Capture:
    start: dict
    trigger: dict
    halt: dict
    counter_epoch: int


def xy_displacement(kinematics, step_distances, before, after):
    """Use the pinned CoreXY transform with distances derived from motor steps."""
    if before.keys() != step_distances.keys() or after.keys() != before.keys():
        raise VerificationError("Incomplete or unexpected motor samples")
    if any(type(value) is not int for values in (before, after) for value in values.values()):
        raise VerificationError("Invalid motor counter")
    if any(not isfinite(value) or value <= 0 for value in step_distances.values()):
        raise VerificationError("Invalid step distance")
    offsets = {name: (after[name] - before[name]) * distance
               for name, distance in step_distances.items()}
    offsets["stepper_z"] = 0.0
    return kinematics.calc_position(offsets)[:2]


def _capture(simulator, axis, direction, speed, budget):
    # Both cleanup operations must be attempted even if arm only partly succeeded.
    try:
        try:
            simulator.arm_endstop(axis)
            capture = simulator.seek(axis, direction, speed, budget)
        finally:
            simulator.cancel_endstop()
    finally:
        simulator.restore_driver()
    if capture is None:
        raise VerificationError("No confirmed trigger")
    return capture


def _check_delta(delta, axis, direction, tolerance, budget):
    if (not all(isfinite(value) for value in delta)
            or not 0 < direction * delta[axis] <= budget
            or abs(delta[1 - axis]) > tolerance):
        raise VerificationError("Unexpected motor displacement")


def verify_axis(simulator, kinematics, rail, axis, step_distances,
                tolerance, search_budgets):
    """Exercise one axis with an offline simulator that owns all staged state.

    The simulator starts with a clear axis and an interlock. Cancel and restore
    are safe after partial arming. Cleanup failures latch the simulator fault.
    Budgets are independent fixture inputs and include travel through halt.
    """
    if axis not in (0, 1):
        raise VerificationError("Only CoreXY X and Y are supported")
    simulator.invalidate(axis)
    try:
        low, high = rail.get_range()
        info = rail.get_homing_info()
        direction = 1 if info.positive_dir else -1
        first_budget, second_budget = search_budgets
        expected = high - low
        if (not all(isfinite(value) for value in
                    (low, high, expected, tolerance, info.speed, first_budget, second_budget))
                or not 0 <= tolerance < expected
                or min(info.speed, first_budget, second_budget) <= 0
                or info.position_endstop != (high if direction > 0 else low)
                or step_distances.keys() != {"stepper_x", "stepper_y"}):
            raise VerificationError("Unsupported rail or verification limits")

        first = _capture(simulator, axis, direction, info.speed, first_budget)
        _check_capture(kinematics, step_distances, first, axis, direction, tolerance, first_budget)
        simulator.release_and_settle(axis, -direction)
        second = _capture(simulator, axis, -direction, info.speed, second_budget)
        _check_capture(kinematics, step_distances, second, axis, -direction, tolerance, second_budget)
        if first.counter_epoch != second.counter_epoch:
            raise VerificationError("Motor counter continuity lost")

        travel = xy_displacement(kinematics, step_distances, first.trigger, second.trigger)
        measured = -direction * travel[axis]
        if (not all(isfinite(value) for value in travel)
                or measured <= 0 or abs(measured - expected) > tolerance
                or abs(travel[1 - axis]) > tolerance):
            raise VerificationError("Trigger-to-trigger travel outside tolerance")

        halt = xy_displacement(kinematics, step_distances, second.trigger, second.halt)
        final_position = (low if direction > 0 else high) + halt[axis]
        if not low <= final_position <= high:
            raise VerificationError("Final halt outside configured range")
        simulator.accept(axis, final_position)
        return measured
    except Exception:
        simulator.reject(axis)
        raise


def _check_capture(kinematics, distances, capture, axis, direction, tolerance, budget):
    trigger = xy_displacement(kinematics, distances, capture.start, capture.trigger)
    halt = xy_displacement(kinematics, distances, capture.start, capture.halt)
    _check_delta(trigger, axis, direction, tolerance, budget)
    _check_delta(halt, axis, direction, tolerance, budget)
    if direction * (halt[axis] - trigger[axis]) < 0:
        raise VerificationError("Halt precedes trigger")
