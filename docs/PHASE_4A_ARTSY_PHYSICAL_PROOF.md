# Phase 4A — First Artsy physical proof preparation

The product goal is autonomous bidirectional homing without manual printhead repositioning. The 15:56 UTC candidate completed stationary checks with four MCUs configured and two accepted samples. The owner observed the entire trial with no unexpected motion, heating or actuation. The candidate stopped, and a later read-only check independently confirmed the original Klippy ready alone, Moonraker connected and both fences absent. The automatic supervisor result remains `rollback-unconfirmed` because its first position-independent HBB check saw the startup default. The later check established service recovery. It did not repeat the rejected HBB and driver snapshot. This evidence is sufficient to prepare the physical experiment. Physical execution and enabling the file-output-only command require separate approval.

## First physical step

The owner reports the toolhead is approximately centered and has remained there during preparation. Positive Y is the selected first axis. Use the as-is position. Confirm the full positive-Y swept path at the current X and Z, including nozzle, bed, cable and toolhead clearance through the intended contact. Artsy's X < −14 mm restricted area remains permitted only inside the independently confirmed Y59–176 corridor. Keep X and Z stationary.

The owner may manually return the toolhead to approximately center **between independent experiments** after the supervised safe recovery procedure. A visual recenter is a new starting condition. Its uncertainty must fit the approved bounds before another seek. No manual repositioning is part of the combined two-seek operation.

### Reviewed settings and live implementation boundary

The current Artsy references are positive Y, `homing_speed: 75 mm/s`, `driver_SGTHRS: 130` on both CoreXY TMC2209 drivers, 0.7 A homing current on both motors in the original macro, and 1.3 A configured run current. The observed pre-trial run and hold currents were about 1.3054 A. The 238.5 mm configured span is a software range. Retain the audited settings as reference inputs for the first live review. Each effective speed, current and threshold must match the approved first-test setup, with readback or transport evidence appropriate to each field. Restore the actual pre-seek driver state rather than a hard-coded nominal current. [Configuration references](ARTSY_COMPATIBILITY.md)

The existing file-output `KVH_OBSERVE_ENDPOINT` flow uses one observed virtual endstop, a private reference and both CoreXY motor counters. It leaves the axis unhomed. It reports driver currents and file-output cleanup evidence, while hardware UART acknowledgement and readback remain unavailable in that mode. The live review must specifically approve a one-shot positive-Y operation, independently supplied bounds, bounded transport cleanup and physical containment. Keep the current file-output admission restriction until that review and separate motion authorization. Do not call the ordinary G28 macro for this observation. Its subsequent moves and coordinate publication are outside the approved observation.

### Establish the bounds independently

The trial starts unhomed. It needs no accepted coordinate or exact starting position. Bound the motion relative to the physically observed pose. Evidence can come from the as-built geometry, a frame-fixed physical reference, or prior documented operation that establishes the same pose envelope, settings and fault limits. Use the actual positive mechanical contact surface, not a bed edge or the configured endstop coordinate. A visual center does not justify using half of 238.5 mm.

| Required evidence | Meaning | Current status |
| --- | --- | --- |
| `C` and contact loading limit | Independently approved clearance and beyond-contact command/load limits, including no-trigger load or dwell the contact can safely tolerate | Open |
| `O_trigger` and `O_limit` | Bounds on additional commanded travel after a trigger and after the seek limit without a trigger | Open |
| `D_near`, `D_far` | Optional distance interval to the intended contact, including pose and measurement uncertainty. Narrows the worst-case contact load and shows whether a proposed cap can reach the contact throughout the start envelope. | Unknown |

For a finite seek cap `S`, require both `S + O_trigger` and `S + O_limit` to fit the approved envelope `C`. The contact loading limit must cover both cases from the earliest possible contact at `D_near`. If there is no independent lower distance bound, assume contact could occur at the start. Where the allowance is stated as equivalent commanded travel after contact, check `S + max(O_trigger, O_limit) − D_near` against that allowance. At a rigid stop, unexecuted commanded travel can still load the mechanism. A short hard-stop dwell, driver current, and contact force are distinct from physical clearance.

An independently safe cap can be approved without knowing `D_far`. The seek may stop short, which supplies no endpoint result and ends the run without an automatic extension or retry. If the goal is to guarantee reaching the contact across the entire admitted starting envelope, add `D_far ≤ S` to the feasibility check. A guaranteed StallGuard detection delay is not assumed. If the fault envelope cannot be independently justified, the seek remains blocked.

Establish the stop budget from evidence appropriate to this hardware and reviewed speed, drive current, acceleration and contact setup. A firmware sample interval, network timeout, operator reaction time, or configured deceleration alone does not bound the combined StallGuard response, command pipeline and mechanical stop. Splitting commanded trigger-to-halt overrun from independent mechanical containment is required. No numeric search distance, stopping allowance or movement is approved in this document.

### Execution contract after approval

Use one owner-confirmed Fedora Bash input on JZ-Main. Reuse the reviewed candidate paths and the detached stationary supervisor's exclusive-host fence, UTC-scoped evidence collection, rollback and desktop report. Admit exactly one seek with an explicit positive Y envelope and independent emergency stop attended. Loss of SSH does not cancel server-side stop and rollback. Never restart the original host until the candidate and outstanding motion are confirmed stopped. If that cannot be established, retain the fence and report the failure for supervised recovery. Do not repeat stationary validation.

## Pass criteria and next step

Record selected axis/direction, approved envelope, initial trusted-state treatment, effective run/hold current, trigger/halt counters, commanded overrun, per-participant stop and masked UART restoration, counter provenance and final invalidation. The operator verifies the actual contact and no unintended movement or excessive overtravel. Stop and keep trust invalid on premature/missing trigger, excessive overrun, disagreement with observed contact, uncertain cleanup, communication loss or unexpected state publication. Do not issue an automatic recovery move.

A successful one-endpoint observation informs a separately approved bounded release and opposite seek from the observed stopped pose, without manual repositioning between legs. Verify signed endpoint travel before accepting machine coordinates. Commanded displacement cannot independently establish contact distance. Retain the directional geometry guard and fail-closed behavior.


## Separately authorized progression

1. **Positive Y observation.** Qualify the first endpoint from the admitted centered pose with no acceptance or automatic release.
2. **Negative Y observation.** Establish and approve a separate negative-direction contact, starting pose, search limit and stop envelope. An independent run may start after the owner's safe visual recenter. Positive-direction evidence does not authorize the negative seek.
3. **Combined bidirectional Y.** Review an independently bounded release and opposite seek from the observed stopped pose, with no manual intervention between legs. Require transport cleanup and signed travel validation before reference acceptance.
4. **Different initial positions.** Expand the verified starting envelope only after the combined run succeeds. Keep each new movement separately authorized until its safety and behaviour are demonstrated.
