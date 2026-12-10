# Phase 4A — One attended positive-Y seek on Artsy

The first physical result is one observed Y+ contact and native sensorless stop, with both CoreXY motors' counters recorded and Y still untrusted. This is the first step toward autonomous bidirectional homing without manual repositioning between seeks. The stationary candidate trial and original-host recovery evidence carry forward.

## Native baseline

The archived Artsy configuration sets Y to 0–238.5 mm, homes toward positive Y, requests 75 mm/s, and uses zero homing retract. Both XY TMC2209 drivers have SGTHRS 130. The existing Y macro sets both motors to 0.7 A before homing and restores their configured run current on success. Its park move, the outer override's Z lift, and native G28 coordinate publication are outside the observation. See the [Artsy configuration audit](ARTSY_COMPATIBILITY.md).

| Behavior | Original legacy Klipper source at `87ac69363aecd51c282999f8bf0f5c3513f58ed2` |
| --- | --- |
| Search distance | CoreXY sets the forced start to `238.5 − 1.5 × (238.5 − 0) = −119.25 mm` and seeks to 238.5 mm. This queues up to **357.75 mm** of relative commanded travel regardless of the initial physical position. Zero retract eliminates the second approach. `klippy/kinematics/corexy.py:55–64`, `klippy/extras/homing.py:176–209`. |
| Speed and acceleration | Native toolhead motion uses the requested 75 mm/s subject to the active velocity limit and ramps with the active acceleration limit. The configured baseline is 500 mm/s and 50,000 mm/s². Confirm the effective limits and keep them at or below the established values. `klippy/toolhead.py:15–49,93–107,464–475,501–543`, `klippy/kinematics/corexy.py:76–89`. |
| Trigger and stop | One Y virtual endstop observes the configured DIAG input. Both CoreXY steppers participate and are on the same MCU. Native homing derives a nominal DIAG polling interval of about 167 µs at 75 mm/s and confirms four samples at 15 µs spacing. MCU trigger callbacks stop the participating step queues. Sampling timings do not bound StallGuard's response to mechanical contact. `klippy/extras/homing.py:8–10,48–110`, `klippy/kinematics/corexy.py:14–19`, `src/endstop.c:28–62`, `src/trsync.c:26–43`, `src/stepper.c:312–338`. |
| Missing trigger | The finite move runs to its scheduled end and native homing reports failure. Standard G28 attempts motor-off on a command error when Klipper is still running. Past successful homing supplies no evidence about prolonged contact if DIAG never triggers. `klippy/extras/homing.py:68–110,259–277`. |
| Driver state | The native TMC virtual endstop stages and restores its applicable homing mode fields at homing events. The Artsy macro separately changes current, and its normal restoration commands can be skipped on an error. The observation must restore the captured pre-seek state on every exit and report whether it was confirmed. `klippy/extras/tmc.py:293–307,489–547`. |

## Minimal test envelope

- Use the owner-confirmed approximately centered pose, with clear Y+ travel at the current X and Z. No homed position or exact starting coordinate is needed. Keep X and Z fixed. The swept path must remain outside Artsy's restricted left-side envelope.
- **Propose 119.25 mm of commanded travel as the first ceiling**, half the configured Y span and one third of the native search. This caps the total commanded excursion and can end short of contact. The configured span and visual center do not establish the contact distance or safe contact load. Approval must cover the swept path and the possibility that the drive continues to the finite limit after contact if StallGuard fails. Shorten the ceiling if that exposure cannot be justified. Leave the seek blocked if no useful safe ceiling can be established. Do not retry or extend the move automatically.
- Use one native Y+ `HomingMove` under the existing private reference, with the established 75 mm/s, SGTHRS 130 and 0.7 A run current on both XY motors. Retain the native DIAG stop and the finite trajectory. The owner's attended power switch provides a separate emergency stop.
- Capture both motors' start, trigger and halt counters, including trigger-to-halt commanded displacement, then cancel/disarm and restore the captured driver state using the existing bounded cleanup. Record a trigger only when the endstop confirms it. Leave Y untrusted on every exit. A pass requires the owner to observe the intended contact, a native trigger and halt, no unintended actuation, and confirmed cleanup. Counter deltas describe commanded steps. They do not measure physical overrun.
- Keep the existing single Fedora Bash input, automatic private desktop report and detached service rollback. Restore the original host only after candidate quiescence is confirmed. An unconfirmed stop or restore is a failed run.

## Live admission

The existing `KVH_OBSERVE_ENDPOINT` in [offline/observe_endpoint.py](../offline/observe_endpoint.py) exercises the private native seek and counters in file-output mode. It rejects live Klippy and reports current without setting the Artsy homing current. The remaining implementation gate is one reviewed, explicitly authorized live admission for this positive-Y observation with bounded temporary current setup and confirmed restoration. Preserve the file-output restriction until that change is reviewed. Ordinary G28 cannot meet the one-seek or untrusted-coordinate criteria.

A positive-Y pass supports a separately approved negative-Y observation. The combined run will then need a bounded release and opposite seek without manual repositioning. Visual recentering is reserved for independent runs.
