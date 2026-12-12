"""Offline verified homing model. This module has no Klipper command entry point."""

from dataclasses import dataclass
from math import isfinite, ulp


class VerificationError(Exception):
    """The simulated sequence could not accept an axis reference."""


@dataclass(frozen=True)
class Capture:
    start: dict
    trigger: dict
    halt: dict
    counter_epoch: int


@dataclass(frozen=True)
class Release:
    start: dict
    end: dict
    counter_epoch: int


class CleanupError(VerificationError):
    """The simulator could not confirm endstop or driver cleanup."""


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
            try:
                simulator.cancel_endstop()
            except Exception as error:
                raise CleanupError("Endstop cancellation failed") from error
    finally:
        try:
            simulator.restore_driver()
        except Exception as error:
            raise CleanupError("Driver restore failed") from error
    if capture is None:
        raise VerificationError("No confirmed trigger")
    return capture


def _check_delta(delta, axis, direction, tolerance, budget):
    if (not all(isfinite(value) for value in delta)
            or not 0 < direction * delta[axis] <= budget
            or abs(delta[1 - axis]) > tolerance):
        raise VerificationError("Unexpected motor displacement")


def verify_axis(simulator, kinematics, rail, axis, step_distances,
                tolerance, search_budgets, *, release_range, max_overrun, capture=_capture):
    """Exercise one axis with an offline simulator that owns all staged state.

    Invalidate, accept and reject must explicitly confirm their transitions.
    Cancel and restore are safe after partial arming. Shutdown is the simulator's
    fallback when cleanup or invalidation cannot be confirmed.
    Budgets are fixture inputs and include travel through halt. A native
    capture may replace the simulated lifecycle when it owns cleanup itself.
    """
    if axis not in (0, 1):
        raise VerificationError("Only CoreXY X and Y are supported")
    try:
        if simulator.invalidate(axis) is not True:
            raise VerificationError("Initial invalidation unconfirmed")
        low, high = rail.get_range()
        info = rail.get_homing_info()
        direction = 1 if info.positive_dir else -1
        first_budget, second_budget = search_budgets
        min_release, max_release = release_range
        expected = high - low
        if (not all(isfinite(value) for value in
                    (low, high, expected, tolerance, info.speed, first_budget, second_budget,
                     min_release, max_release, max_overrun))
                or not 0 <= tolerance < expected
                or not 0 < min_release <= max_release < expected
                or not 0 <= max_overrun < max_release
                or min(info.speed, first_budget, second_budget) <= 0
                or info.position_endstop != (high if direction > 0 else low)
                or step_distances.keys() != {"stepper_x", "stepper_y"}):
            raise VerificationError("Unsupported rail or verification limits")

        first = capture(simulator, axis, direction, info.speed, first_budget)
        first_tail = _check_capture(kinematics, step_distances, first, axis, direction,
                                    tolerance, first_budget, max_overrun)
        release = simulator.release_and_settle(axis, -direction, max_release)
        backoff = _check_release(kinematics, step_distances, first, release, axis,
                                 -direction, tolerance, release_range)
        if -direction * (first_tail[axis] + backoff[axis]) <= 0:
            raise VerificationError("Release did not clear the first trigger position")
        second = capture(simulator, axis, -direction, info.speed, second_budget)
        second_tail = _check_capture(kinematics, step_distances, second, axis, -direction,
                                     tolerance, second_budget, max_overrun)
        if release.end != second.start or release.counter_epoch != second.counter_epoch:
            raise VerificationError("Motor counter continuity lost before second search")

        travel = xy_displacement(kinematics, step_distances, first.trigger, second.trigger)
        approach = xy_displacement(kinematics, step_distances, second.start, second.trigger)
        if any(abs(total - (tail + away + seek)) > 1e-8
               for total, tail, away, seek in zip(travel, first_tail, backoff, approach)):
            raise VerificationError("Movement segments do not reproduce trigger travel")
        measured = -direction * travel[axis]
        if (not all(isfinite(value) for value in travel)
                or measured <= 0 or abs(measured - expected) > tolerance
                or abs(travel[1 - axis]) > tolerance):
            raise VerificationError("Trigger-to-trigger travel outside tolerance")

        final_position = (low if direction > 0 else high) + second_tail[axis]
        if not low <= final_position <= high:
            final_release = simulator.release_and_settle(axis, direction, max_release)
            final_position += _check_release(kinematics, step_distances, second,
                                             final_release, axis, direction,
                                             tolerance, release_range)[axis]
            if not low < final_position < high:
                raise VerificationError("Final release did not return inside configured range")
        if simulator.accept(axis, final_position) is not True:
            raise VerificationError("Acceptance unconfirmed")
        return measured
    except BaseException as error:
        try:
            if simulator.reject(axis) is not True:
                raise VerificationError("Rejection unconfirmed")
        except BaseException:
            simulator.shutdown()
            raise
        if isinstance(error, CleanupError):
            simulator.shutdown()
        raise


def _check_release(kinematics, distances, capture, release, axis,
                   direction, tolerance, release_range):
    if (release.start != capture.halt
            or release.counter_epoch != capture.counter_epoch):
        raise VerificationError("Motor counter continuity lost at release")
    delta = xy_displacement(kinematics, distances, release.start, release.end)
    _check_delta(delta, axis, direction, tolerance, release_range[1])
    if direction * delta[axis] < release_range[0]:
        raise VerificationError("Release too short")
    return delta


def _check_capture(kinematics, distances, capture, axis, direction,
                   tolerance, budget, max_overrun):
    if type(capture.counter_epoch) is not int or capture.counter_epoch < 0:
        raise VerificationError("Missing or invalid motor counter provenance")
    trigger = xy_displacement(kinematics, distances, capture.start, capture.trigger)
    halt = xy_displacement(kinematics, distances, capture.start, capture.halt)
    _check_delta(trigger, axis, direction, tolerance, budget)
    _check_delta(halt, axis, direction, tolerance, budget)
    tail = xy_displacement(kinematics, distances, capture.trigger, capture.halt)
    if (not 0 <= direction * tail[axis] <= max_overrun
            or abs(tail[1 - axis]) > tolerance):
        raise VerificationError("Trigger-to-halt overrun outside authorized limits")
    return tail


@dataclass(frozen=True)
class AdaptiveSpan:
    """Offline policy only: configured working range never changes."""
    low: float
    high: float
    extension: float
    tolerance: float
    learned: float = None

    def __post_init__(self):
        values = (self.low, self.high, self.extension, self.tolerance)
        if not all(isfinite(v) for v in values):
            raise VerificationError("Nonfinite adaptive configuration")
        if not self.low < self.high or self.extension < 0:
            raise VerificationError("Invalid working range or extension")
        if not isfinite(self.ceiling) or self.tolerance < 0:
            raise VerificationError("Invalid search ceiling or tolerance")
        if self.learned is not None and (
                not isfinite(self.learned) or not 0 < self.learned <= self.ceiling + ulp(self.ceiling)):
            raise VerificationError("Learned span outside authorized envelope")

    @property
    def span(self):
        return self.high - self.low

    @property
    def ceiling(self):
        return self.span + self.extension

    @property
    def reference(self):
        return self.span if self.learned is None else self.learned

    def limit_coincident(self, budget, trigger_distance, guard):
        # A guard is an explicit diagnostic exclusion, not proof of contact.
        if (not all(isfinite(v) for v in (budget, trigger_distance, guard))
                or not 0 < trigger_distance <= budget + 1e-9
                or not 0 < guard):
            raise VerificationError("Invalid trigger guard inputs")
        return budget - trigger_distance <= guard + 1e-9

    def opposite_budget(self, inward_from_trigger):
        """Debit net inward displacement including first stopping overrun."""
        if not isfinite(inward_from_trigger) or not 0 < inward_from_trigger < self.ceiling:
            raise VerificationError("Invalid release displacement")
        return self.ceiling - inward_from_trigger

    def assess(self, observed, *, complete, cleanup_confirmed,
               limit_coincident=False):
        if not complete or not cleanup_confirmed:
            return "fault"
        if not isfinite(observed) or not 0 < observed <= self.ceiling + 1e-9:
            return "fault"
        if limit_coincident:
            return "suspect_trigger"
        if abs(observed - self.reference) > self.tolerance + 1e-9:
            return "review"
        return "consistent" if self.learned is not None else "calibration_required"

    def learn(self, observed, *, complete, cleanup_confirmed,
              limit_coincident=False, inspected=False):
        """Return a new policy only after separate explicit calibration approval."""
        verdict = self.assess(observed, complete=complete,
                              cleanup_confirmed=cleanup_confirmed,
                              limit_coincident=limit_coincident)
        if not inspected or verdict in ("fault", "suspect_trigger"):
            raise VerificationError("Calibration not authorized or evidence invalid")
        return AdaptiveSpan(self.low, self.high, self.extension,
                            self.tolerance, observed)

    def propose(self, samples):
        from statistics import median

        if len(samples) < 2:
            raise VerificationError("Review at least two observations")
        if any(not isfinite(span) or not 0 < span <= self.ceiling + ulp(self.ceiling) for span in samples):
            raise VerificationError("Observation outside the active search envelope")
        if max(samples) - min(samples) > self.tolerance + 1.e-9:
            raise VerificationError("Observed spread exceeds the configured comparison tolerance")
        return self.learn(median(samples), complete=True, cleanup_confirmed=True, inspected=True)


def _fits_travel(required, available, step):
    # An owner-rounded endpoint may denote the same motor target. Reject
    # ambiguous half steps and any extra commandable step. Never round a move.
    noise = ulp(required) + ulp(available)
    if required <= available + noise:
        return True
    if not step or required - available + noise >= step / 2:
        return False
    target = round(available / step) * step
    return max(abs(required - target), abs(available - target)) + noise < step / 2


def released_position(policy, anchor, anchor_direction, final_direction, span, inward_delta,
                      *, require_working_fit=False, step_distance=0.):
    """Locate a held coordinate in the native endstop frame."""
    if (anchor_direction not in (-1, 1) or final_direction not in (-1, 1)
            or not all(isfinite(v) for v in (anchor, span, inward_delta))
            or span <= 0. or final_direction * inward_delta >= 0.):
        raise VerificationError("Invalid released position evidence")
    if require_working_fit:
        if policy.learned is None:
            raise VerificationError("A learned span is required for working-range acceptance")
        if not isfinite(step_distance) or step_distance < 0:
            raise VerificationError("Invalid motor step distance")
        if anchor != (policy.high if anchor_direction > 0 else policy.low):
            raise VerificationError("Configured anchor does not match the homing endpoint")
        for source, available in (("learned", policy.learned), ("measured", span)):
            if not _fits_travel(policy.span, available, step_distance):
                raise VerificationError(
                    f"Configured working range [{policy.low:g}, {policy.high:g}] exceeds the verified contacts "
                    f"({source} span {available:g} mm)")
    terminal = anchor if final_direction == anchor_direction else anchor + final_direction * span
    position = terminal + inward_delta
    if not policy.low <= position <= policy.high:
        raise VerificationError("Released position outside the configured working range")
    return position
