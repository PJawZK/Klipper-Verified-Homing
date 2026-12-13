"""Prepare an inactive Artsy X-limit overlay and a witnessed-reference proposal."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from statistics import median

from offline.verified_homing import AdaptiveSpan, VerificationError, released_position


OBSERVATION = "Physical X endpoint observation: "
WITNESS = "Operator-confirmed X samples: "


def witnessed_x_pairs(report):
    """Recover the two witnessed samples without accepting a coordinate."""
    pending = None
    samples = []
    lines = report.splitlines()
    if "FINAL: session-complete" not in lines or not any(
            line == "PASS: original Klippy ready alone and Moonraker reconnected." for line in lines):
        raise VerificationError("The commissioning report lacks confirmed rollback")
    for line in lines:
        if OBSERVATION in line:
            pending = json.loads(line.split(OBSERVATION, 1)[1])
        elif WITNESS in line:
            if pending is None:
                raise VerificationError("Witness confirmation has no X observation")
            recorded = json.loads(line.split(WITNESS, 1)[1])
            span = pending["commanded_span"]
            if recorded != [sample["commanded_span"] for sample in samples] + [span]:
                raise VerificationError("Witness list differs from the observed spans")
            samples.append(pending)
            pending = None
    if len(samples) != 2:
        raise VerificationError("Exactly two operator-confirmed X pairs are required")
    return samples


def reference_proposal(samples, *, anchor, x_max, tolerance):
    if len(samples) != 2:
        raise VerificationError("Exactly two operator-confirmed X pairs are required")
    spans = []
    starts = []
    ceilings = []
    settings = None
    previous_end = None
    previous_provenance = None
    for sample in samples:
        legs = sample["legs"]
        if (sample["axis"] != "x" or sample["outcome"] != "pair_observed"
                or sample["park_y"] != 118.5 or sample["limit_coincident"] is not False
                or sample["reference_accepted"] is not False or sample["x_untrusted"] is not True
                or sample["y_retained"] is not True or sample["safe_to_rollback"] is not True
                or [leg["direction"] for leg in legs] != [-1, 1]):
            raise VerificationError("X observation is incomplete or unconfirmed")
        first, second = legs
        release, held = sample["release"], sample["final_release"]
        provenance = first["counter_provenance_before"]
        if (release["start"] != first["halt"] or release["end"] != second["start"]
                or held["start"] != second["halt"]
                or (previous_end is not None
                    and (first["start"] != previous_end or provenance != previous_provenance))):
            raise VerificationError("X observation or inter-run counter continuity is missing")
        for leg in legs:
            fingerprint = (leg["speed"], leg["configured_sgthrs"], leg["current_applied"],
                           leg["current_before"], release["speed"], release["settle_seconds"])
            if (leg["outcome"] != "trigger" or leg["leg_confirmed"] is not True
                    or leg["limit_coincident"] is not False
                    or leg["counter_provenance_before"] != provenance
                    or leg["counter_provenance_after"] != provenance
                    or leg["current_after"] != leg["current_before"]
                    or (settings is not None and settings != fingerprint)):
                raise VerificationError("X settings, trigger, or driver restoration differ")
            settings = fingerprint
        span = sample["commanded_span"]
        if (type(span) not in (int, float) or not math.isfinite(span) or span <= 0.
                or sample["trigger_to_trigger_xy"] != [span, 0.]
                or release["commanded_xy"] != [5., 0.] or held["commanded_xy"] != [-5., 0.]):
            raise VerificationError("X span or release accounting is invalid")
        ceilings.append(sample.get("budget", span))
        spans.append(span)
        starts.append(first["start"])
        previous_end = held["end"]
        previous_provenance = provenance

    if starts[0] == starts[1]:
        raise VerificationError("X samples start at the same captured position")
    if max(spans) - min(spans) > tolerance:
        raise VerificationError("X sample spread exceeds the selected tolerance")
    learned = median(spans)
    policy = AdaptiveSpan(anchor, x_max, max(0., max(spans) - (x_max - anchor)), tolerance, learned)
    # Check the held coordinate of each sample as well as the full work range.
    for sample in samples:
        delta = sample["legs"][-1]["commanded_overrun_xy"]
        if delta[1] != 0.:
            raise VerificationError("Orthogonal X stopping displacement")
        released_position(policy, anchor, -1, 1, sample["commanded_span"],
                          delta[0] + sample["final_release"]["commanded_xy"][0],
                          require_working_fit=True)
    return {
        "anchor": anchor, "candidate_x_max": x_max, "comparison_tolerance": tolerance,
        "learned_span": learned, "operator_observed_spans": spans,
        "search_ceiling": min(ceilings),
        "observed_motion": {
            "speed": settings[0], "sgthrs": settings[1], "homing_current": settings[2],
            "restored_current": settings[3], "release_speed": settings[4],
            "release_settle": settings[5],
        },
        "requires_fresh_comparison": True,
    }


def candidate_overlay(base, x_max):
    base = Path(base)
    if (not base.is_absolute() or any(char in str(base) for char in "\n\r[]#*?")
            or not math.isfinite(x_max)):
        raise VerificationError("Use an absolute, literal candidate config path and a finite limit")
    return f"[include {base}]\n\n[stepper_x]\nposition_max: {x_max:.12g}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--report-sha256", required=True, help="digest of the reviewed report")
    parser.add_argument("--candidate-config", type=Path, required=True)
    parser.add_argument("--anchor", type=float, required=True, help="independently confirmed X− anchor")
    parser.add_argument("--x-max", type=float, required=True, help="owner-approved inboard limit")
    parser.add_argument("--tolerance", type=float, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new private staging directory")
    arguments = parser.parse_args()
    try:
        data = arguments.report.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        if digest != arguments.report_sha256:
            raise VerificationError("Report checksum differs from the reviewed copy")
        samples = witnessed_x_pairs(data.decode("utf-8"))
        proposal = reference_proposal(samples, anchor=arguments.anchor, x_max=arguments.x_max,
                                      tolerance=arguments.tolerance)
        overlay = candidate_overlay(arguments.candidate_config, arguments.x_max)
        proposal.update(report_sha256=digest, candidate_base=str(arguments.candidate_config))
        os.umask(0o077)
        arguments.output.mkdir(mode=0o700)
        (arguments.output / "printer-x-acceptance.cfg").write_text(overlay)
        (arguments.output / "x-reference-proposal.json").write_text(json.dumps(proposal, indent=2) + "\n")
    except (OSError, KeyError, TypeError, IndexError, ValueError, VerificationError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
