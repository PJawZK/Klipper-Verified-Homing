# Phase 2B — Native Klippy safety findings

**The standalone motion command remains blocked.** Both pinned hosts exposed a provisional coordinate through a synchronous position callback and a native G-code macro. Both also left changed TMC host state after an injected partial setup write without sending the homing end event. The offline proof can progress independently of those live integration gaps.

## Test evidence

The fixture runs the original Klippy reactor, configuration loader, CoreXY/toolhead, G-code dispatch, homing and TMC2209 modules. It uses Klipper's `-i/-o/-d` test mode with a Linux MCU protocol dictionary compiled from each pin. Only a command output file is opened for MCU traffic. No MCU process is launched. The fixture injects historical counters and faults at named boundaries while leaving the surrounding native host paths intact.

| Evidence | Outcome | Limit |
| --- | --- | --- |
| Offline model | Validates both configured signs, nonzero min, separate release and overrun budgets, direction and drift, counter epochs and segment continuity, explicit coordinate transition acknowledgements, and cancellation/restore failures. | The fixture owns the safety budgets and the invalidation/interlock contract. The model cannot infer hardware position or recover lost counter provenance on its own. |
| Source methods | The pinned `StepperPosition` and CoreXY conversion record trigger and halt separately and convert raw counter deltas across a simulated coordinate relabel. Axis-specific and all-axis invalidation have the expected scope. | These checks compile only the selected source bodies and use simulated counters. |
| Native host on both public pins | The same configured X virtual endstop armed, stopped and rearmed for opposite searches with both CoreXY motors attached. The configured synthetic fixture resolved negative X, positive Y, 75 mm/s and the 283.5 mm X range. The host converted the recorded synthetic search span to X with no orthogonal travel. | Native file output supplies the move-end time as the trigger. The test exercises the real host path through arming, stop and capture. It cannot characterize DIAG, StallGuard, MCU stop timing or real travel. |
| Native state and recovery | Current `clear_homing_state("x")` preserved Y/Z. Legacy `CoreXYKinematics._motor_off(print_time)` cleared all three axes without changing host motor-enable flags. The kinematics rejected ordinary motion on cleared X. Enabled ForceMove could then relabel and mark X homed again, and the macro saw the change. | The private legacy callback only invalidates host limits. Preserved enable flags do not establish physical torque. Marshalling commands through the G-code mutex cannot prevent the synchronous publication or provide a durable failure interlock. |
| Native TMC lifecycle | Run/hold current pairs set to distinct runtime values and the selected driver's host register values were preserved across both nominal searches and a lost-response injection after native `home_wait`. An injected lost acknowledgement after endstop arm skipped stock cancellation. A separate failure on the second TMC setup write bypassed the end event and left changed cached fields on both pins. | File output cannot read back registers or confirm restoration after a genuine UART disconnect. A synthetic end event or repeated stock home cannot guarantee recovery. |
| Native emergency behavior | After the injected setup fault, normal M112 invoked Klippy shutdown and subsequent ordinary G-code motion was rejected. The runner required the shutdown exit and a sentinel emitted after the assertions. | Tests verify the native host shutdown path. They do not establish what drivers or motors do after physical communication loss. |
| Optional Artsy callbacks | Registered the reviewed private BDsensor handlers against the legacy native event bus with a mock probe. Real XY move begin/end left the probe untouched. Deliberately emitting the rails-begin event for that XY rail changed the probe's `homing` flag even without Z-probe participation. | Probe I/O, timers, Z behavior, macro includes and on-printer execution remain outside the test. The private source is optional and stays outside Git. |

Public pins are legacy `87ac69363aecd51c282999f8bf0f5c3513f58ed2` and current `f7e0207c4e82c1961476874aad070b1dfc76667e`. See the [Phase 1 source map](PHASE_1_FEASIBILITY.md#interface-map) for direct source links. Additional references are [legacy ForceMove][legacy-force], [current ForceMove][current-force], and [legacy][legacy-m112] and [current M112][current-m112].

## Overrun and release

Stock non-probe `HomingMove` assigns the configured endpoint to the trigger and reconstructs the halt with per-stepper overrun (`extras/homing.py:125–134` legacy, `136–145` current). Its position updates are published immediately. Both native hosts accepted a test-only history injection of two extra steps per XY motor. They represented X249.525 after the X249.5 trigger, rejected a further outward normal move, and accepted a normal checked move ending at X247.5. This demonstrates that a checked inward release is possible in the stock coordinate system. The injected numbers say nothing about Artsy's actual stopping distance or clearance.

The offline model validates halt displacement against a distinct overrun ceiling before permitting a release. It verifies independently captured release boundaries, direction, distance, orthogonal drift and counter epoch. It requires the release to clear the first contact and ties its end counters to the second seek's start. For the final overrun case the accepted coordinate is derived from the verified endpoint plus overrun and bounded inward-release deltas, and must land strictly inside the configured range. The displacement cross-check sums first trigger-to-halt, release and second start-to-trigger. It confirms consistency of sampled segments, which share the same commanded step history. A coordinate-only reset may preserve those counters. Reset, reconnect, unexplained offset or loss of raw continuity must invalidate provenance on the adapter side.

## Smallest upstream interface to investigate

Provide a **scoped single-axis homing transaction** at the toolhead/kinematics boundary. Let it run the existing configured-endstop move and a strictly checked release against a private axis frame and independently authorized motion envelope. Return trigger/halt counts and counter provenance. Until commit, preserve native status as untrusted for the selected axis, keep provisional positions private from position callbacks and macros, and prevent conflicting normal, force-move and print entry points. Commit the final coordinate and homed flag together after validation. On abort, invalidate state without requiring motor-off where the kinematics supports retaining hold.

The transaction needs a matching endstop/driver lifecycle guarantee: a successful or partially successful prepare must register targeted cancellation and restoration actions whose outcomes are observable. Both phases need failure handling before start, after partial prepare, during capture/release, and during commit or abort. When cancellation, invalidation or restoration cannot be confirmed, latch fault and use native shutdown, with explicit supervised recovery. No fallback to ordinary G28. Keep the existing M112 path. These requirements should be proven in the native host before proposing an experimental command or hardware deployment.

An eventual opt-in interface could take a single axis and use the loaded rail/direction/speed and existing virtual endstop. The independently approved physical search/release envelope and tolerance are prerequisites. Do not expose a motion command while the isolation and cleanup findings remain unresolved.

## Reproduce

- Default suite: `python3 -B -m unittest discover -s tests -v`. Source-method checks are skipped without `KVH_SOURCE_ROOTS`.
- Pin-aware suite: set `KVH_SOURCE_ROOTS` to trusted colon-separated `klippy` directories, then run the same command.
- Native suite: use the dictionary build and command in [the CI workflow](../.github/workflows/epicwolf.yml). Optional private probe evidence uses `--bdsensor /path/to/BDsensor.py` on the legacy invocation.

Next hardware acceptance gate requires a native private-state and cleanup proof first. Then confirm actual contact positions, measured stopping allowance and safe inward release, Artsy's corridor and Z clearance, current/velocity settings, and operator-controlled emergency stop before an owner-approved single-endpoint test. No physical test was run.

[legacy-force]: https://github.com/Klipper3d/klipper/blob/87ac69363aecd51c282999f8bf0f5c3513f58ed2/klippy/extras/force_move.py#L127-L135
[current-force]: https://github.com/Klipper3d/klipper/blob/f7e0207c4e82c1961476874aad070b1dfc76667e/klippy/extras/force_move.py#L118-L138
[legacy-m112]: https://github.com/Klipper3d/klipper/blob/87ac69363aecd51c282999f8bf0f5c3513f58ed2/klippy/gcode.py#L320-L321
[current-m112]: https://github.com/Klipper3d/klipper/blob/f7e0207c4e82c1961476874aad070b1dfc76667e/klippy/gcode.py#L341-L342
