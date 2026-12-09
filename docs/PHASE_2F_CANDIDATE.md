# Phase 2F — Single-endpoint candidate

The opt-in `KVH_OBSERVE_ENDPOINT AXIS=X` or `AXIS=Y` runs in the isolated native file-output fixture. It executes one checked seek in the configured direction, records the native trigger/halt counts and signed CoreXY overrun, reports current settings, provenance and host stop results, and closes with the axis unhomed. Admission requires an independently supplied fixture envelope and budget. A changed capture generation or cleanup error prevents a success report. No release, retry, opposite search, G28 replacement or live command activation is included.

## Transport and counter evidence

- `serialhdl.py` adds optional acknowledgement deadlines through reactor completions. A timed-out notification is removed by ID. The serial receive path ignores retired IDs, so a late acknowledgement cannot satisfy another command or terminate the receiver. Other callers retain their existing indefinite acknowledgement wait.
- `mcu.py` uses bounded, one-shot queries for synchronizer stop and associated position recovery. The existing five-second query timeout provides a host communication deadline, not a physical stopping allowance. Trigger completion includes remaining scheduled movement in its host deadline. Cancellation independently attempts all armed synchronizers, records individual outcomes and propagates uncertainty to native homing shutdown handling. A lost cleanup acknowledgement never implies remote cancellation.
- `stepper.py` exposes the connection generation plus history-invalidation indicators for direction/kinematics changes and failed recovery queries. The isolated observer checks both motor generations before and after the seek. Tests change a generation without changing sampled positions and verify rejection. These markers do not identify a silent firmware reset that the live host has not detected. Native shutdown remains fail-closed, and real transport reset/reconnect injection and history continuity across the production connection remain required.
- The observational report distinguishes host cleanup completion from unavailable MCU write acknowledgement and target readback in file output. The transport fixture exercises IFCNT acknowledgement and a separate readback path, and the cleanup fixture tests partial write/restoration failure. Live TMC restoration still uses existing UART transaction waits, which can block on lost acknowledgement. Applicable readable fields need masked comparison against the real pre-operation state and separately labeled outcomes for acknowledged-only or unavailable readback. This is a remaining software gate. Ordinary UART callers retain their existing timeout behavior.

## Install and rollback rehearsal for legacy Artsy

The inventory tool is local and read-only. The owner can run `python3 scripts/artsy_inventory.py --klipper <installed-tree> --config <primary-config> --python <service-interpreter> --service <klipper-unit>` locally. It fingerprints the tracked diff, untracked Python host sources, recursively included configuration files, interpreter binary and effective systemd definition. Reconcile those fingerprints and the actual service invocation against the candidate before approval. Keep the results private until paths and diagnostics are reviewed. Missing includes, inaccessible service metadata or an unreconciled installed diff block installation. The script has been exercised on an isolated include fixture only.

1. Save the original source tree and dirty files, BDsensor source, complete configuration tree and includes, interpreter and virtual environment, original service and drop-ins. Record checksums and verify that the original can be started using the saved paths.
2. Build the candidate under a separate directory and virtual environment against the pinned legacy branch. Reconcile the BDsensor integration against the inventory and test the complete configuration offline. Prepare a disabled alternate unit using explicit candidate paths. Preserve the original unit and tree. The candidate must never run concurrently with the original host.
3. Rehearse switching back without connecting to a printer. Rollback means stop the candidate, restore the original unit/drop-ins and explicit paths, restart the original host under owner control, and confirm version, config, MCU connectivity and readiness before owner-directed motion. A reconnect or a rejected observation requires the owner's supervised recovery.

No firmware source or protocol dictionary changes are introduced by these drafts. Existing firmware should suffice if Artsy's installed dictionary supports the existing commands and responses for endstop/trsync, position recovery and UART. The synthetic Linux dictionary does not establish that about the deployed firmware. Compare the deployed protocol dictionary against the required commands offline before approving the candidate. A mismatch blocks the candidate; no reflash is part of this phase.

## Acceptance checklist

**Required before hardware:** Verify bounded live UART restore, applicable masked readback, per-MCU stop confirmation and reset-aware counter provenance under transport fault injection. Verify exact deployed host/config identity, BDsensor integration, existing firmware protocol compatibility and rollback. Have the owner independently approve one axis, known starting pose and clearance, direction, current, speed, search budget, stopping allowance and recovery plan. Confirm emergency-stop access.

**First supervised observation after authorization:** Use exactly the approved axis and pose for a single bounded seek. Record communication, trigger/halt counters, commanded overrun, and restoration results. Stop on any uncertainty and leave the axis unhomed. Real trigger latency, load response, actual holding behavior and usable clearance at contact are physical evidence for that supervised stage. No counter-based result establishes independent physical position.

## Review heads

| Target | Exact commit | Changes |
| --- | --- | --- |
| [Legacy host #9](https://github.com/PJawZK/klipper_jz/pull/9) | `440b7b100e0d21c4e30df7fa03ec35bbae7e2683` | 3 files, +83/−18 |
| [Upstream host #10](https://github.com/PJawZK/klipper_jz/pull/10) | `afd8a405b5ae5fe7fdf2708ab25f8151cd774ddc` | 3 files, +83/−18 |

The [CI matrix](../.github/workflows/epicwolf.yml) retains earlier pins and adds bounded-transport variants for both hosts.
