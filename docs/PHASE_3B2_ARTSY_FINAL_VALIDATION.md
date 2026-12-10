# Phase 3B.2 — Final offline validation and stationary startup gate

## Evidence accepted

The owner upload records a successful final static check (SSH exit 0). The original service stayed active at PID 1116 and its four checked inputs (printer config, resolved Mainsail include, Artsy macros and BDsensor) matched. The candidate runs the reviewed legacy commit `ae67559aa4f24dc2049fb4df97b55817b29e87cd`. The candidate-only ShakeTune patch resolves Klipper source and logs from the staged package location, and the reported resolutions select the candidate directories. Both virtual SD declarations point to the candidate G-code directory. ShakeTune's explicit result folder is candidate-local. The shown unit uses separate candidate paths and `Restart=no`. The unrelated legacy audio-unit warning did not change the reported exit status. Backup, dependency installation, native compilation and static diagnostics are complete per the owner. Reuse those results.

The upload ends with **hardware-free configuration loading pending**. It contains excerpts and paths, so the exact staged ShakeTune code cannot be loaded from the upload. The remaining test runs the exact staged Klippy configuration loader, including normal includes, option consumption and add-on constructors, then stops before the identify/connect/ready events. It uses no G-code, API socket or hardware transport. This is native config-loading evidence, separate from a file-output connection or a stationary live startup.

## Retained dictionaries and auxiliary fixtures

The upload lists the Phase 3A retained primary dictionary and a second `out/klipper.dict` under the original tree. The test compares their hashes and classifies both by their `MCU` constant. A filename or MCU family alone is insufficient deployment provenance. Earlier evidence tied the retained primary dictionary to the BIN/ELF and matched active metadata, with no direct flashed-image readback.

| Controller | Fixture choice | Scope |
| --- | --- | --- |
| Primary (STM32G0B1) | Phase 3A retained dictionary | XY, initial connection and custom BDsensor schemas. |
| CB1 (Linux) | Existing pinned legacy Linux CI file-output dictionary | Generic Linux MCU and common message parser checks. Actual CB1 constants and Linux pin mappings remain unverified. |
| EBB36 (STM32G0B1) | Retained primary dictionary as a schema surrogate for shared stepper, UART and SPI operations | Same MCU family only. Do not bind it as an authenticated EBB36 dictionary or infer build constants, pin assignments or device behavior. |
| HBB (RP2040) | Existing Linux CI dictionary as a schema surrogate for button and NeoPixel commands | Generic command signatures only. Do not use it to create an RP2040 file-output connection or validate pins/timing. Use a legacy RP2040 build dictionary for a future board-family simulation and an attributable deployed dictionary for exact compatibility. |

No auxiliary dictionary is necessary for pre-identify configuration loading. Full four-controller file-output configuration encoding still needs suitable board dictionaries and independent attribution. Avoid substituting primary data under the three auxiliary names. The staged config probe below does not start a reactor or construct an MCU transport. Fixture checks do not replace the required observation of all four actual controllers on a later approved stationary startup.

## ShakeTune review

- The constructor has a default under the original printer data tree. The staged explicit `result_folder` supersedes that option default. A separate `RESULTS_BASE_FOLDER` still refers to the original config area if a caller reaches that fallback. The excerpt establishes the definition but does not establish all callers or reachability. The report below inventories those callsites from the exact staged package. Any constructor or ready path that falls back to original storage blocks startup.
- The fixed `/tmp/shaketune-{name}.csv` path is used by the accelerometer workflow. Graph code removes CSV files, so the original and candidate could collide via shared temporary names during a measurement. The configuration probe uses a private scratch `/tmp`. For the stationary startup leave ShakeTune measurements and graph generation uninvoked. Resolve temp isolation and every result fallback before admitting any ShakeTune commands. Static validation alone cannot demonstrate runtime cleanup or path isolation.
- Exact staged identity consists of the ShakeTune Python tree digest plus the reviewed source/log-path delta. Record Git HEAD and describe from the original linked source when its own Git metadata exists. A copied package can lack that metadata. A missing version label or an unrelated enclosing checkout is insufficient to identify an upstream release. The report labels provenance and prints the digest of the staged Python files by relative name and content. BDsensor's exact file hash is checked against the previously reconciled archive.

## Off-device continuation

The owner probe exited 2 before configuration loading because Bubblewrap was unavailable. The [off-device continuation and single Fedora Bash export](PHASE_3B2_ARTSY_OFF_DEVICE.md) supersede the earlier on-device probe. The previous probe is retained in Git history.

## Readiness and rollback

**Static staging, original-host rollback preparation and exact off-device configuration loading passed.** See the [rehearsal results](PHASE_3B2_ARTSY_OFF_DEVICE.md#exact-configuration-rehearsal-result) and [stationary startup proposal](PHASE_3C_ARTSY_STATIONARY_TRIAL.md). A Bubblewrap, configuration, add-on provenance or path-isolation failure stops the gate. If any fallback callsite is reachable during config or ready callbacks and resolves outside candidate storage, resolve that candidate-side defect before requesting startup approval.

A later stationary startup requires separate explicit approval, evidence that the original host has exited and cannot auto-start during the trial, an available emergency stop path, and the agreed single-host rollback. Normal Klippy startup can issue MCU configuration and driver register writes. Require expected controller identities, clean identify/configure and candidate readiness with no unexpected actuation or writes into original paths. Stop on any identity or readiness discrepancy, transport fault, unexpected register/current state, or original-path access. Then stop the candidate, confirm its controller handles are released, restore the original service alone, and verify its original invocation, Moonraker reconnection and ready state. Leave the snapshot untouched for contingency recovery. Physical motion is a separate gate.

## Verification performed in the workspace

The reviewed legacy Klippy loaded the synthetic CoreXY configuration with the reactor idle in pre-identify state. Its native message parser loaded the retained primary dictionary and existing legacy Linux fixture and resolved the representative primary, CB1, EBB36 and HBB command groups listed above. The primary protocol checker also passed all five role flags. These fixture tests reused existing compiled assets. The workspace's read-only user-namespace map prevented running Bubblewrap here, and the exact staged ShakeTune bytes were unavailable. The owner attempt confirmed the untouched original process and returned before calling the loader. See the off-device continuation for the current workflow.
