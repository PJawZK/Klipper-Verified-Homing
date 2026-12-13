# SPDX-License-Identifier: GPL-3.0-or-later
"""Offline restricted-span evidence. Never grants motion or coordinate trust."""

from dataclasses import dataclass
from math import isfinite
from statistics import median


def positive(value):
    return type(value) in (float, int) and isfinite(value) and value > 0


@dataclass(frozen=True)
class RestrictedObservation:
    axis: str
    span: float
    conditions: str
    start_id: str
    complete: bool
    cleanup_confirmed: bool
    limit_coincident: bool
    counter_continuous: bool
    both_releases_confirmed: bool
    operator_confirmed: bool

    def eligible(self):
        return (
            self.axis in ("x", "y")
            and positive(self.span)
            and isinstance(self.conditions, str) and bool(self.conditions.strip())
            and isinstance(self.start_id, str) and bool(self.start_id.strip())
            and self.complete is True
            and self.cleanup_confirmed is True
            and self.limit_coincident is False
            and self.counter_continuous is True
            and self.both_releases_confirmed is True
        )


@dataclass(frozen=True)
class RestrictedReference:
    axis: str
    full_reference: float
    full_tolerance: float
    restricted_reference: float
    restricted_tolerance: float
    conditions: str

    def __post_init__(self):
        if (self.axis not in ("x", "y")
                or not all(positive(v) for v in (
                    self.full_reference, self.full_tolerance,
                    self.restricted_reference, self.restricted_tolerance))
                or not isinstance(self.conditions, str) or not self.conditions.strip()
                or self.restricted_reference <= self.restricted_tolerance
                or self.full_reference - self.full_tolerance
                   <= self.restricted_reference + self.restricted_tolerance + 1.e-9):
            raise ValueError("Invalid or overlapping restricted comparison ranges")

    def classify(self, observation):
        if (not observation.eligible() or observation.axis != self.axis
                or observation.conditions != self.conditions):
            return "invalid_evidence"
        if abs(observation.span - self.full_reference) <= self.full_tolerance + 1.e-9:
            return "full_span"
        if abs(observation.span - self.restricted_reference) <= self.restricted_tolerance + 1.e-9:
            return "restricted_candidate"
        return "unknown_span"


def propose_restricted(samples, *, axis, full_reference, full_tolerance,
                       restricted_tolerance, max_spread, min_samples=2):
    """Review-only median proposal from distinct, owner-confirmed observations."""
    if (type(min_samples) is not int or min_samples < 2
            or not positive(max_spread)
            or not positive(restricted_tolerance)
            or max_spread > 2 * restricted_tolerance
            or not positive(full_reference) or not positive(full_tolerance)):
        raise ValueError("Invalid restricted calibration criteria")
    samples = tuple(samples)
    if len(samples) < min_samples:
        raise ValueError("More restricted observations required")
    if any(not sample.eligible() or sample.axis != axis
           or sample.operator_confirmed is not True for sample in samples):
        raise ValueError("Restricted observation not qualified")
    if len({sample.start_id for sample in samples}) != len(samples):
        raise ValueError("Distinct witnessed starts required")
    if len({sample.conditions for sample in samples}) != 1:
        raise ValueError("Restricted measurement conditions differ")
    spans = tuple(sample.span for sample in samples)
    spread = max(spans) - min(spans)
    if spread > max_spread + 1.e-9:
        raise ValueError("Restricted observation spread exceeds criterion")
    reference = RestrictedReference(axis, full_reference, full_tolerance,
                                    median(spans), restricted_tolerance,
                                    samples[0].conditions)
    if any(reference.classify(sample) != "restricted_candidate" for sample in samples):
        raise ValueError("Not every observation fits the proposed restricted reference")
    return reference, {"spans": spans, "minimum": min(spans),
                       "maximum": max(spans), "median": reference.restricted_reference,
                       "variation": spread, "start_ids": tuple(s.start_id for s in samples)}
