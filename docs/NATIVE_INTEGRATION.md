# Native Verified Homing development

The normal Klipper host is the production development path. Artsy's witnessed adaptive XY, native BDsensor Z and cold START_PRINT milestones stand. The attended supervisor remains a pinned diagnostic and regression fixture. Heating, extrusion, virtual SD jobs and frontend interaction belong to the normal installed stack.

## Explicit command

The `[verified_homing]` extra defaults to disabled. An enabled section without per-axis tolerances exposes read-only status. A tolerance enables learning for its axis. A reviewed reference enables ordinary verification of that axis using `VERIFIED_HOME AXES=<ordered calibrated axes> CLEARANCE=1` for explicitly attended use. Individual X or Y and ordered multi-axis requests are supported. Each axis uses its native homing direction. Callers must establish physical clearance for every move including misses and releases. Multi-axis requests do not insert an intermediate park. Artsy should use separate Y and X calls with the ordinary Y118.5 park between them from an independently established clear-X start. The restricted-region recovery design remains a separate effort.

Each configured axis accepts a reviewed `x_reference` or `y_reference`, its comparison tolerance and optional search extension. These are commanded-span evidence, not mechanical position measurements. They persist as ordinary Klipper config and require owner review after changes in mechanics or calibration conditions. The extension adds to the live rail span. A larger reference does not enlarge the travel budget or working rail. Optional `homing_current` applies a bounded temporary reduction and restores runtime state. Without it, verification leaves motor current at its existing runtime value. No duplicate axis, driver or geometry definitions are introduced.

On the reviewed legacy core, a one-axis capability is bound to the reactor greenlet executing the macro. Native HomingMove, stop confirmation, trigger/halt counters, bounded driver restoration and the existing paired verifier perform the work. The core admits only the configured extra's active capability. No Artsy trial token or temporary socket is required. Native motion is released after each successful reference publication. A mismatch leaves the failed axis unhomed and ordinary motion fenced until an explicit retry of that axis or restart. Unconfirmed cleanup or position invokes native shutdown. An invalid preflight leaves prior references alone. Other axes retain their existing trust when the failed operation only affects one axis.

The extra uses standard Klipper console and `objects/query` status. The enabled native path publishes per-axis calibration settings and the last axis result, measured span or failure reason. Ordinary G28 and the wrapper registration chain are untouched. Explicit verification initially rejects pending or active virtual SD work, including invocation from an active print-start macro. Print normally after homing from the console or an idle macro. An integration that invokes verification from inside a running job needs its own native ordering and admission tests.

## Reversible Artsy installation gate

Prepare the ordinary legacy host from the pinned `ae67559aa4f24dc2049fb4df97b55817b29e87cd` candidate source and reviewed Python environment. In an offline candidate copy apply the existing `patches/artsy-phase4a-legacy.patch` followed by `patches/native-verified-homing-legacy.patch`. Install `extras/verified_homing.py` under `klippy/extras`, the shared pair engine from `scripts/artsy_phase4a_observer.py` as `klippy/kvh_pair_engine.py`, and `offline/verified_homing.py` as `klippy/verified_homing.py`. Use a normal Klippy launch rather than the supervisor's observer entry point.

Reconcile the effective staged printer and add-on tree, native X237 limit, 0.6 mm nozzle and intended Z maximum of 235.1 mm against the current owner configuration and reviewed hashes. The revised Orca cube already passed static review and needs no separate export for this phase. Preserve BDsensor, ShakeTune and existing active config and macros. Keep the existing Moonraker socket path and Moonraker service. Before activation, capture the original service definition and files needed for rollback and verify exclusive MCU ownership. A separately approved service cutover can then use one Klippy instance on the ordinary socket. Rollback restores the original launch and configuration and verifies original Klippy ready alone with Moonraker reconnected. No instructions here authorize installation or a service change.

First verify read-only status and existing frontend functionality from the normal interface. After separate movement approval, test idle native Y and X verification with the reviewed corridor park, then ordinary positioning, native Z and cold START_PRINT. Compare the native status and observed outcomes against the existing evidence. Only then authorize heated start and the reviewed cube from the normal UI.

## Coverage and remaining work

Legacy file-output scenarios exercise native G-code mutex ownership, macro calls, individual and ordered combined axes, alternate configured directions, homing_override, safe_z_home, blocked queued virtual SD, cooperative asynchronous competing motion, optional current restoration, mismatch invalidation, explicit retry, G1 after publication, native G28 Z, probing and M112. Trigger positions and UART responses are injected. Both public pins retain stock and read-only status tests. The command-motion patch currently targets the reviewed legacy core. Port the small admission and enable-completion hooks to the upstream private-reference base before claiming upstream motion parity.

Remaining stages include integrated Moonraker subscriptions and normal-socket validation on Artsy, motion admission inside virtual SD jobs, and a transparent native G28 opt-in that preserves wrapper composition. Keep future restricted-Y recovery in the Artsy policy layer. No deployment, heating or movement occurred in development.

## Travel information and native calibration save

`VERIFIED_HOMING_STATUS` and the `verified_homing` status object expose `minimum`, `maximum`, `working_span`, `learned_reference_span` and `latest_measured_span` for each axis. `learned_minus_configured` and `measured_minus_configured` are signed differences in millimeters, with corresponding `_percent` fields relative to the configured working span. Missing evidence is reported as null. Each axis retains its own latest complete, trustworthy commanded span for the current host session, including a complete pair that was rejected by the learned comparison. An incomplete or suspect pair does not replace valid measurement evidence.

The console reports nonzero differences when displaying status and after successful verification. Positive values mean the comparison or measurement spans farther than the configured working range, as expected with deliberately conservative limits. This information does not participate in tolerance evaluation, native containment or coordinate publication.

## Native reference lifecycle

Set `enabled: true` and the selected axis tolerance, for example `y_tolerance: 1.0`, under `[verified_homing]`. Add a reviewed search extension only when the physical fixture calls for it. No initial reference is needed. The learned reference and metadata are generated by the commands.

1. From an independently established safe pose, issue `VERIFIED_HOMING_LEARN AXIS=Y CLEARANCE=1`. Each command runs one bounded bidirectional sample and final release. Repeat explicitly for more samples. Use the same axis and stable native settings. For Artsy, retain the established Y-first and clear-X geometry policy. Learning is available for X and Y individually.
2. Review individual spans, minimum, maximum, mean, median and variation in `VERIFIED_HOMING_STATUS` or the standard status object. The shared policy proposes the median once at least two valid samples fit the existing comparison tolerance as a spread. This checks repeatability within the collection sequence. Consecutive commands can begin from the previous release, so the samples do not establish independent starting-position coverage.
3. Use `VERIFIED_HOMING_REJECT_REFERENCE AXIS=Y` to discard an unstaged collection. To accept a proposal, issue `VERIFIED_HOMING_STAGE_REFERENCE AXIS=Y`. The current conditions must match the sample set. Staging exposes the pending value and queues the reference and versioned metadata in Klipper's configfile API. Run native `SAVE_CONFIG` to write the autosave block and restart. Keep replaceable manually seeded references in the main config or its autosave block, since native SAVE_CONFIG rejects conflicts with included values.
4. After reload, use the normal `VERIFIED_HOME` command with the saved reference. Learning leaves the sampled axis unhomed and keeps the ordinary motion fence in place until a successful verified operation or restart. Normal coordinate acceptance still requires its own reference agreement, working-range containment and cleanup. An accepted calibration does not approve any working-range change.

Deliberate relearning uses the same commands and can propose a repeatable span outside the old reference tolerance. Unsuccessful or incomplete samples cannot stage a reference. Rejecting a proposal, collecting more samples, and ordinary verification leave the prior active reference alone. After staging, restart without SAVE_CONFIG to discard the pending replacement. The separate explicit stage command can also save a successful ordinary verification sample when no learning collection exists for that axis.

The status object reports separate `measurement_changed` and `working_range_changed` flags against saved conditions. Measurement conditions cover configured direction, speed and acceleration, native endstop pin, motor step geometry and inversion, SGTHRS, sense resistor, effective current and the release profile. The working-range record covers the limits and native anchor. Legacy references with no metadata report unknown compatibility. Changed conditions are informational during status queries and verification. They do not modify clearance, containment or coordinate trust.

The legacy file-output lifecycle test covers initial learning without a reference, a ceiling-coincident failed sample, an inconsistent collection, rejection, median proposal, explicit staging, native autosave write and config readback, both compatibility flags, relearning outside the previous tolerance and verified homing after reload. It injects trigger positions and UART responses. The fixture intercepts the restart request and reloads the extra from the saved file in the same isolated process.

## Normal-socket launch prepared for review

Use a separate candidate directory, for example `/home/biqu/KVH-Preparation/native-candidate`, with its own copied config, verified legacy source, ARM64 Python environment and candidate log. Retain the two existing source patches in the order documented above. Carry over the accepted add-ons and resolved active includes. Review the effective X237, Z235.1 and 0.6 mm nozzle settings against the owner's updated files. Preserve the existing Moonraker-visible G-code storage in the candidate `virtual_sdcard` section for future normal use. Keep the candidate config private and use it explicitly for calibration edits and SAVE_CONFIG.

The reviewed cutover can use a dedicated drop-in for the existing `klipper.service`. Preserve the service's user, groups and original unit. This is the intended launch shape, subject to reconciliation with the actual staged paths and existing service environment.

```ini
[Service]
WorkingDirectory=/home/biqu/KVH-Preparation/native-candidate/klipper
ExecStart=
ExecStart=/home/biqu/KVH-Preparation/native-candidate/venv/bin/python /home/biqu/KVH-Preparation/native-candidate/klipper/klippy/klippy.py /home/biqu/KVH-Preparation/native-candidate/config/printer.cfg -I /home/biqu/printer_data/comms/klippy.serial -l /home/biqu/KVH-Preparation/native-candidate/logs/klippy.log -a /home/biqu/printer_data/comms/klippy.sock
```

Before authorizing cutover, verify the existing effective unit, separate configuration and app paths, file permissions, one Klippy process, idle heaters, and that removing the dedicated drop-in restores the original launch. Snapshot the current unit metadata and effective paths privately. Do not copy a virtual environment between arbitrary paths without checking its wrappers and Python runtime. If the candidate exits, loses API readiness or reports MCU/configuration errors, stop it and confirm its process is gone before restoring the original unit. Remove only the candidate drop-in, reload systemd, start the original unit, and verify original Klippy is ready alone and Moonraker reconnects on the usual socket. The original source, environment and config are retained throughout. The dedicated candidate log and autosave files remain available for diagnosis.

This is a prepared cutover design. The current effective Artsy configuration and operator approval are required before staging or switching any service. Normal-socket readiness, movement and heated testing are separate gates.

## Owner-operated persistent installation

The single JZ-Main launcher for the reversible stationary install downloads the pinned `99e40be0de0198543c85fcc43eb1989cac70e646` calibration payload and the pinned installer, checks all SHAs, and submits one authenticated SSH job. Select `install`, `rollback` or `collect` in the same launcher. The SSH password is the readiness confirmation. Privileged work uses the existing noninteractive sudo authorization. The owner attends the printer, keeps virtual SD idle and heaters off, leaves the HBB controls untouched and keeps the power cutoff within reach. The installer does not submit heating, home, move, extrusion or print commands.

The cutover creates an attempt-specific source copy under `~/KVH-Preparation/native-candidate-<attempt>/klipper`. It reuses the staged Python 3.9 environment without reinstalling Python or dependencies. It verifies the staged tracked source and archived add-on fingerprints, copies the staged BDsensor and ShakeTune files and retains loose original add-ons in the copy where absent. Original source, environment, service definition and add-on links stay intact. The dedicated drop-in for the existing `klipper.service` points the process at the **live** `~/printer_data/config/printer.cfg` and the existing serial, log and Moonraker socket. The original `printer.cfg`, mode and effective unit are backed up privately before the change. The other active include files remain in place. The normal config root is writable from Moonraker and calibration SAVE_CONFIG applies to that same main file.

The only active config changes are X maximum **237.0 mm** and this new section, inserted above the saved calibration block. The installer requires the already corrected nozzle **0.6 mm** and Z maximum **235.1 mm**, and verifies the effective settings again after startup. It checks the current on-disk include graph against the already-running config, with only the reviewed numeric edits allowed. A startup macro or unexpected include change stops the cutover. It preserves the original G-code path.

```ini
[verified_homing]
enabled: true
x_extension: 19
x_tolerance: 1
y_extension: 5
y_tolerance: 1
homing_current: 0.7
```

The acceptance job requires exclusive Klippy ownership, all four MCU identities and fresh telemetry, normal ready state, no homed axes, inactive virtual SD, idle HBB and zero heater targets. Through Moonraker it verifies the active process, writable config and G-code roots, exact live config bytes, Klipper log access, native status and the fresh console response from `VERIFIED_HOMING_STATUS`. It exercises one stationary restart through Moonraker and rechecks readiness and identity. Browser and KlipperScreen visual acceptance remains owner-observed. After the private desktop report says `FINAL: installed-stationary`, verify the usual console, config editor, log viewer, configuration restart and G-code list are available in the normal frontend. Confirm no unexpected activity. That milestone authorizes no motion.

PID 1 owns the bounded job and the rollback callback. Loss of SSH does not cancel either. An armed failure stops and verifies the candidate gone before restoring the original config and removing only the installer drop-in. A completed install stays running. Use the same launcher with `rollback` for later restoration while idle. The rollback saves the then-current main file privately before restoring the pre-install copy, so post-install calibration and main-file edits remain recoverable. Other config files were not edited by the installer. Restore requires proof that original Klipper is ready alone and Moonraker has reconnected. `collect` retrieves the last attempt without resubmitting. A power loss mid-cutover can leave the launch gate closed. Use rollback before further service changes. An unconfirmed candidate stop leaves the recovery receipt intact and prevents starting a competing host.

### Subsequent attended calibration

After separate movement approval, use the normal console and establish a physically safe start with X in the unrestricted region. Collect and review Y samples first with `VERIFIED_HOMING_LEARN AXIS=Y CLEARANCE=1`. Accept the proposed median with `VERIFIED_HOMING_STAGE_REFERENCE AXIS=Y`, then use `SAVE_CONFIG`. Learning leaves Y unhomed, and the save restarts Klipper. After readiness, use `VERIFIED_HOME AXES=Y CLEARANCE=1` from a freshly confirmed safe pose before commanding the ordinary Y118.5 intermediate park. Do not send that park using an observed or staged coordinate.

With verified Y parked in the corridor, collect X with `VERIFIED_HOMING_LEARN AXIS=X CLEARANCE=1`, review and stage its proposal, then save. The second restart clears the previously homed state. Re-establish physical clearance, verify Y first, park Y at 118.5, verify X, then use an independently checked inboard pose and native Z homing. At each step inspect the native status and hold on any unexpected motion, lost reference or cleanup failure. Never assume the prior XY or Z state survived SAVE_CONFIG. After successful native calibration and verified XYZ, validate the ordinary cold START_PRINT branch separately. Use the already reviewed cube through the normal frontend only after separate heated-test authorization.

The first stationary install attempt timed out during preflight before arming any config or service change. The original report did not identify the subprocess. The updated installer uses a local clone and pinned checkout, copies the reviewed add-ons and retained helper, and reports a named step and duration limit before subprocess operations. Failed preflight attempts keep their own diagnostics and cannot collide with a fresh attempt.
