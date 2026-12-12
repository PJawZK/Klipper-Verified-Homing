## Decision Log

- 2026-12-09: Standalone extension first; potential upstream contribution after testing.
- 2026-12-09: Use EpicWolf for persistent development knowledge; keep generic validation separate from printer-specific geometry.
- 2026-12-09: Initial experimental command before G28 integration; phase 1 is source analysis only.
- 2026-12-09: Keep manual Codex lifecycle and defer hook wiring until native event delivery is verified. Gate standalone verified homing on provisional-state isolation and reliable cancellation, restore and invalidation.
- 2026-12-09: Keep Phase 2 as a simulator-only proof. Native Klipper integration requires validated state isolation, driver cleanup and a failure interlock.
- 2026-12-09: Gate the experimental command on a private native homing transaction with observable arm/restore and commit/abort outcomes. Run both public pins in CI with Klippy's file-output MCU.
- 2026-12-09: Keep generic lifecycle cleanup in two experimental Klipper drafts. Preserve the independent verification logic and gate native sequencing on a checked private coordinate and admission scope.
- 2026-12-09: Use the existing native queue and the extension's validator for a single-axis private reference. Limit the experiment to file-output hosts without an API socket and keep hardware readiness separate.
- 2026-12-09: Keep synchronizer cleanup independently reviewable. The proposed operator interface observes one endpoint and leaves the axis invalidated, with file-output admission retained.
- 2026-12-09: Keep KVH_OBSERVE_ENDPOINT file-output-only and leave the observed axis unhomed. Test live-worthy transport behavior separately from the owner hardware procedure.
- 2026-12-10: Share the native cleanup deadline across participants and reserve time for TMC2209 restoration. Keep verification limited to file output until owner-reviewed transport and physical gates pass.
- 2026-12-10: Use passive artifacts and existing diagnostics first. Keep stationary fault injection, reconnect and hardware motion separately authorized.

- Adaptive homing keeps parsed working travel, the authorized extension, and the learned trigger span separate. A learned span cannot expand travel. Artsy fixture ceilings remain separate from the generic calculation. A tolerance edit changes evaluation and preserves compatible measured reference data.

- The adaptive menu uses the native configured span plus the owner's selected extension directly. Remove the provisional Artsy adaptive setting and leg caps. Preserve the opposite release debit, finite commanded trajectory, near-limit diagnosis and separate observation-only validation.

- Learn a private adaptive Y comparison span only after at least two fresh operator-confirmed pairs from distinct safe starts, completed release and cleanup, and a sample spread within the configured tolerance. Save the median on separate confirmation. Keep search bounds and coordinate trust independent of the learned reference.

- Auto uses two complete runs without a saved reference and one with a compatible reference. Always double-check uses two. Both runs must pass and agree within tolerance. An automatic repeat from the inward release does not provide a second distinct-start learning sample.

- Preserve the native configured positive Y endstop as the machine anchor. Compute the accepted held coordinate from the final run's signed trigger span and negative-trigger-to-release counter displacement. Keep the saved span as comparison evidence and retain the configured working range. Qualify publication in the isolated native fixture before enabling a live command.

- Use an explicit per-session opt-in and one supervised menu selection for live Y publication. Read back the candidate's homed axes and held coordinate before clearing the motion receipt. Preserve the movement fence during stationary inspection and restore original Klipper on session exit.

- Use one attended menu action to verify Y, publish the reference and execute a single supervised Y+ position traverse to an operator-selected inboard target. Keep the ordinary motion fence and end the session with automatic rollback after final coordinate readback.

- Rehearse normal G-code verified Y and ordinary motion, then reuse the pair observer for negative-first X in file output. Keep X observation-only and require verified Y inside Artsy's corridor. Scope TMC phase synchronization to the active checked reference when the verified command owns the G-code mutex.

- Use the existing authenticated supervisor for the first live normal-command checkpoint. Dispatch verified Y and one ordinary G1 to the established Y118.5 park, with an exact one-use toolhead permit. End with rollback while live X containment awaits review.

- Admit one attended X− observation only after the normal verified Y park and exact continuity with its held motor counters. Require a separately entered contained travel ceiling. Keep Y trusted during the X observation, leave X unhomed, and perform no automatic release or reverse move.

- Run the first bidirectional X observation in one session after verified Y and the corridor park. Require separate X− and X+ ceilings and confirm both releases. A miss or suspect trigger prevents continuation at that end. Preserve X as unhomed while collecting repeatability evidence.

- Commission X with distinct witnessed starts inside the supervised corridor, while keeping X unhomed. Allow two native fixture sequence orders with externally established start geometry. Coordinate publication requires the working range to fit the conservative contacts and retains the native X− anchor.

- Follow a fresh accepted Artsy XY cycle with a separately selected inboard park and the existing Z-only homing override. Derive nozzle X from the configured mesh reference and probe offset, preserve the XY motor continuity checks, and end with XYZ readback and original-host rollback.

- Preserve existing Klipper sequencing, homing direction, G28 and macro composition. The next Artsy checkpoint runs the exact installed already-homed START_PRINT branch under the candidate fence, with heat and motion excluded during the branch.

- Develop Verified Homing for the normal Klipper host and existing Moonraker socket. Preserve the supervisor as a pinned diagnostic fixture and leave printing and heating to native Klipper.
- 2026-12-12: Reuse the reviewed Phase 3B.2 tree for native cutover. Fence the experimental supervisor until hash-checked rollback and keep the live config path for Moonraker and SAVE_CONFIG.
- 2026-12-12: Keep comparison tolerance separate from owner working limits and search extension. Require learned and fresh span support and actual release fit. Native learning establishes no coordinate. Preserve existing calibration and expanded limits. No automatic restricted recovery from span alone.
