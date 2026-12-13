# STATUS — Klipper Verified Homing

_Updated 2026-12-13_

## 🚀 Next quest

Modern branch: validate the new bounded UART and virtual-pin restoration patches in CI, then integrate temporary current restoration. Read docs/DEVELOPMENT_HANDOFF_2026-12-13.md before work.

## Context
- Modern code checkpoint f401253; both CI jobs passed in run 49128605041, including patched transport and stock/disabled/preview host reruns. Modern runtime is not deployable yet.
- Artsy b4a5a95 stationary and post-rejection idle lifecycle physically accepted; all motors off, axes unhomed, heaters zero, no recurring errors. Restricted Y observations 104.4125/108.2125 mm are not approved calibration. Legacy branch 193888b has tested offline restricted model only; native calibration and recovery remain pending.
- Generic installer must not inherit Artsy HBB or fixed hardware requirements. Read-only modern checker exists; actual install lifecycle pending. Full cross-branch history and next gates in docs/DEVELOPMENT_HANDOFF_2026-12-13.md.
- Owner confirmed individual and combined G28 XYZ, parking and current restoration on 4e102f3. Restricted Y measured 104.4125 mm and was rejected. Idle timeout failures and stationary stepper_x OTPW are recorded in docs/ARTSY_NATIVE_ACCEPTANCE.md.
- Optional reachability, parks and ordering now share symmetric X/Y rules. Independent phase speeds and receipt-backed Artsy update are prepared for off-device review.
- Native G28 reuses parsed homing motion and exposes stock, unrestricted and policy admission. Artsy has an attended provider and proposed wrapper migration. Hardware acceptance remains pending.
- Physical XY passed on 575f17b after stationary acceptance. Y +0.600 mm and X +0.400 mm versus saved references, both within tolerance. Current restoration and G1 positioning passed. See the acceptance record.
- The second X seek missed its step deadline. The MCU shutdown preceded cleanup errors. GC duration is unknown. See docs/ARTSY_TIMING.md. Range and failure changes are tested off-device only.
- Persistent UART update passed. Both saved references, XY publication, BDsensor Z, cold START_PRINT and the already-homed cube passed on the normal host. Owner accepted motion qualitatively. See docs/ARTSY_NATIVE_ACCEPTANCE.md for measurements and later expanded limits.
- Native learning now supports reference-free per-axis sampling, review, rejection and deliberate relearning. Explicit staging and native SAVE_CONFIG persist a reviewed median and separate measurement/working-range metadata.
### Earlier development and trial history
- The cold-start report recorded X273.625 mm against 273.425 mm (+0.200 mm) and Y240.8125 mm against 240.81875 mm (−0.00625 mm). Both passed the existing 1 mm tolerance. The references and tolerance are unchanged.
- The standalone read-only extra registers native status and an opt-in G-code status command. Both public pins exercised disabled and enabled modes, ordinary G28 and probing in file output. Normal-host motion admission remains open.
- Attended cold START_PRINT passed on 4f1f8c8. The saved default mesh loaded with XYZ unchanged at X91.240/Y118.500/Z0.280. The owner observed intended operation. Original Klipper recovered alone and Moonraker reconnected.
- The owner witnessed successful option 20 XY motion on 7113f2b. The report logged commanded spans of Y241.000 and X273.4125 mm, accepted readback X234.425/Y118.5 with both axes homed, restored XY current, and clean original-host/Moonraker rollback.
- The owner confirmed the full attended cycle on debe950, including the inward park, 15 mm lift and native BDsensor Z approach. The candidate read back X91.240/Y118.500/Z0.280 with xyz homed and unchanged XY counters during Z. Original Klipper recovered alone and Moonraker reconnected.
- The first X237 candidate stopped during configuration loading. Exact archived-config parsing showed that the include wrapper lost the main-file autosave BDsensor Z offset. The corrected candidate changes X maximum after normal parsing and preserves calibration.
- The owner confirmed Artsy X−34 and candidate-only X237. Option 20 loads the inactive overlay and witnessed proposal, requires a fresh X comparison and reads back both homed axes before rollback. The witnessed run ended at XY.
- Built and tested the offline X reference importer using the private witnessed Artsy report. It reproduced 273.425 mm and produces a candidate-only X limit overlay. Native print-handoff CI loads that overlay. A live candidate limit and a fresh comparison remain pending.
- X commissioning logged two distinct witnessed samples, 273.4125 and 273.4375 mm, with clean rollback and no save action. The native XY-to-Z handoff passes with an isolated hypothetical reduced X rail. Live X acceptance remains blocked by the current X249.5 working limit.
- The 273.4375 mm adaptive X run completed its motion. The interrupted rollback report confirmed original service running and candidate inactive. It stopped before readiness verification completed and contained no final result. The next launcher can archive that partial report after confirming original readiness and Moonraker live.
- The first live combined sequence logged 273.4125 mm commanded X span and clean rollback. The owner observed no physical issue. A subsequent menu editing report showed literal Backspace control bytes. Interactive worker submission now requests a dedicated PTY.

- The first live X− observation hit the intended contact at 142.6125 mm commanded within the 150 mm ceiling. The owner witnessed it. Y stayed at 118.5 mm, driver restoration passed, X stayed unhomed and original Klipper recovered.

- Artsy option 16 passed: normal G-code accepted Y at 2.675 mm, issued G1 to Y118.5 and read back 118.5 before clean rollback. The commanded Y displacement was 115.825 mm.

- Both automatic Y traverses accepted Y=2.675 mm, reached their commanded targets of 238.0 and 237.5 mm, and rolled back cleanly. The owner observed no apparent skipping. Exact physical clearance was unmeasured.

- Live Y publication succeeded at 2.675 mm with owner observation. The original startup check stopped at a traceback header. Automatic read-only follow-up confirmed original Klippy ready alone, Moonraker connected and both fences gone. The traceback body was unavailable.

- The attended retry passed Always double-check with two 240.8000 mm commanded spans and Auto with two independent 240.8125 mm spans. Cleanup, inward releases and original-host rollback were confirmed. The dedicated G-code command remains file-output-only. The attended supervisor may opt into a separate one-shot publication endpoint.
- Auto passed the attended check. The first double-check run completed, then the supervisor stopped before run two while the idle timer was still in Printing. Original Klippy and Moonraker recovered. The fix requires Ready or Idle before run two within the existing telemetry window.

- The attended reference-learning session completed four adaptive pairs, including each final 5 mm inward release. Commanded spans were 240.8125–240.8250 mm. Two operator-confirmed samples produced a 240.818750 mm comparison reference. A fresh run was consistent and rollback confirmed original Klippy ready alone and Moonraker connected.

- Five attended adaptive observations returned commanded spans of 240.8000–240.8250 mm. The owner observed normal operation. Primary, CB1, EBB36 and HBB sampled zero invalid bytes, and HBB's nine cumulative retransmitted bytes were unchanged in the sample window. The previous rollback report specifically showed print standby and inactive virtual SD with the original host idle timer still in Printing. The follow-up confirmed original Klippy ready alone.

- At the owner's request, adaptive Y uses the active span and the entered extension directly, without preset extension, tolerance or leg-distance caps. Independent and original paired menu actions retain their prior fixture bounds. The adaptive endpoint guard and observation-only behavior remain.

- The first attended adaptive run accepted a 5 mm extension and 1 mm tolerance and previewed 243.5 mm. The first seek triggered at 119.10 mm, 0.15 mm before its 119.25 mm fixture limit, and the 0.25 mm guard ended the observation without release or reversal. Cleanup was confirmed. Later read-only recovery confirmed original Klippy ready alone and Moonraker connected. No calibration was learned.

- The owner handoff records independent Y+ and Y− observations and a complete automated Y+ / release / Y− session on the bidirectional branch. The commanded span was 240.0125 mm against the 238.5 mm configured span. Both independent Y− triggers were four steps from the limit. The combined first leg was also near its limit. No coordinate acceptance or trusted learning followed.

- 2026-12-10 owner reports: 101.45 mm Y+ trigger before 119.25 mm limit, zero commanded overrun, clean rollback; then three seeks at 116.40 / 36.40 / 81.20 mm in one candidate with 0 / 0 / 0.0125 mm commanded overrun. XY release/re-enable, driver restoration, MCU stop and untrusted Y confirmed. Final idle gate was unconfirmed; appended read-only check verified original Klippy ready alone, Moonraker connected and both fences absent. See docs/PHASE_4B_ARTSY_BIDIRECTIONAL_OBSERVATION.md.

- The new branch preserves one-shot and existing Y+ behavior, adds independent Y- and a paired observation with explicit separate second-leg ceiling. Proposed 5 mm release at 20 mm/s and 1 s settle; 238.5 mm opposite-leg maximum is not a physical authorization. Coordinate acceptance remains disabled. Local native/EpicWolf execution unavailable; branch CI is required. No physical deployment.

- The next session passed staged verification, then stopped before service changes on 25 cumulative primary MCU invalid bytes. The follow-up qualifies original-host cumulative counters with fresh traffic and unchanged error counts inside the same launch. Candidate and rollback stay strict.

- The first live development-session attempt stopped in the staged Git scan before changing services. The direct pinned-tree verification replaces this scan and retains the manifest gate. This historical attempt did not reach a seek; subsequent physical evidence above supersedes its status.

- The latest physical run confirmed native XY enable completion, then failed on UART contention in current preparation before the seek. Restoration could not be confirmed, the candidate shut down, and the original host remained fenced in the report. The 119.25 mm ceiling stays unchanged.

- The next retry stopped in preflight before service changes, with an unprivileged command timeout and no motion. The follow-up improves operation reporting and bounds a cheaper staged Git scan separately.

- The 17:49 UTC read-only verification confirmed a new host boot, original Klippy ready alone, Moonraker connected, candidate and supervisor inactive, and both runtime fences absent. Recovery did not validate the experimental seek.

- The owner observed positive-Y motion that stopped short. The candidate log shows the driver enable callback entering lookahead flush during a native drip move, followed by a stepcompress invalid sequence and shutdown. Counter provenance changed, trigger and halt counters were unavailable, and MCU stop and UART restoration were unconfirmed. The candidate stopped and the report ended with the original host inactive and fenced. The logged requested position is not physical travel. Keep the 119.25 mm ceiling unchanged pending recovery and fault review.

- The first Phase 4A trial aborted before the seek because HBB idle-side scripts hit the observer command guard. The owner observed no motion. The original host and Moonraker recovered. Review the narrow callback fix before another authorized seek.

- Candidate passed stationary checks with owner observation. Original-host recovery was independently confirmed. Repeat stationary validation is unnecessary.
- The owner selected positive Y and plans visual recentering only between independent runs. The combined bidirectional run must need no manual repositioning between seeks.
- The 75 mm/s, SGTHRS 130 and 0.7 A settings remain the reviewed references. A longer seek needs separate physical containment evidence and execution approval.

## Modern TMC checkpoint — 2026-12-13
- 8dae9a1 adds bounded serial acknowledgement, one-shot query, UART admission, IFCNT and masked readback; 813f980 adds TMC2209 virtual-pin partial preparation and independent restoration callbacks; 8d0d14a adds eight fault-injection tests; 862c11d wires modern CI.
- Validation pending: no local bootstrap, guard, Node or Python tests executed in connector-only session. Check exact CI run and fix failures before accepting the port. No hardware authorization or deployment.
- Remaining: integrate bounded temporary run/hold current changes with exact prior raw register and requested hold state restoration; test partial current preparation, unequal run/hold and shared deadline. Modern MCU endstop cleanup still uses native unbounded acknowledgement; do not claim a globally bounded unwind. Native verified motion remains gated.

### Modern TMC CI follow-up
- 862c11d native CI applied both patches and passed 8 UART + 6 transport tests; native fixture incorrectly called home_wait after automatic cancellation. 9078365 retained file-output write injection, 89930f1 preserved modern primary-error expectations, 92cde8d selected automatic cleanup and restoration-failure fixtures.
- 92cde8d native log again passed all 14 tests and advanced through partial setup restoration to the two-endstop cancellation-order assertion. 2cca06b changes modern unwind to reverse order, retaining the existing assertion and idle-state checks. Corrected CI not yet verified. No local EpicWolf tools executed; no fabricated bug shards or session IDs. Temporary current restoration and globally bounded MCU cleanup remain open.

### Native restoration checkpoint (8378baa)
Uploaded native-stock-host CI log confirms 8 UART and 6 transport tests pass, both --expect-cleanup native scenarios (including --fail-restore) pass, and reverse-order unwind is validated. Patched disabled fixture failed because it still expected manual cancellation. 6240e22 adds --expect-cleanup only to patched disabled/preview invocations; pristine and transport-only expectations remain unchanged. Full CI remains pending; no hardware validation. Next: temporary current restoration and bounded MCU cleanup. Connector-only session; local EpicWolf tools not executed.

### Temporary current checkpoint
804a937 full modern CI confirmed successful (run 49135760497). 99e15b3 adds modern-tmc-current.patch: explicit TMC2209 prepare_homing_current(hmove, run_current, hold_current), native current calculation, readable CHOPCONF snapshot, cached write-only IHOLD_IRUN snapshot, requested hold preservation, pre-mutation cleanup registration, reverse attempted-register restoration and evidence labels. 0e9d635 adds four current fault tests; 4204aea applies patch in modern CI. New CI pending. API is explicit and not yet called by verified motion; no default current/config changes. IHOLD_IRUN acknowledgement is not physical readback. Fully bounded MCU cleanup remains next; no hardware deployment or local EpicWolf tools executed.

### Bounded MCU cleanup checkpoint
f711104 passed full CI (49135954463). ee40cec adds modern-bounded-cleanup.patch layered after transport, UART, restoration and current patches: bounded disable ACK, per-trigger participant deadlines, bounded endstop state and trigger-position queries, attempted-endstop tracking, and shared five-second cleanup budget reserving the last 2.5 seconds for driver restoration. Existing native home_wait interface retained for wrappers and fault fixtures. d738a62 and f1f9dfb extend tests; e43f0e5 enables patch in CI (49136209639 queued when checked). No hardware validation, no local EpicWolf execution. Native trigger wait, step generation/flush, third-party wrapper behavior and serial generation continuity are not proven bounded; do not claim a hard end-to-end deadline. Next after green CI: audit opt-in and cleanup lifecycle, then port private motion reference with counter continuity and admission checks. Temporary current API remains explicit and not wired into verified motion.

### Explicit transaction admission checkpoint
6e77411 passed full modern CI (49136254921). 045e7ce adds modern-transaction-opt-in.patch: HomingMove(..., verified=False) default, explicit verified driver preparation/restoration and bounded cleanup, and temporary current API admission gate. b2f2adf updates native fixture to opt in only for verified fault scenarios; c78ab70 updates regression tests and adds stock bypass coverage; edfaa36 separates ordinary stock/disabled/preview from opted-in fault runs. New CI pending. Transport patch itself still changes native MCU cancellation; this is not byte-identical upstream behavior. Private motion reference not yet ported; next is private coordinate reference/counter continuity and integration. No physical deployment or local EpicWolf tools executed.

### Modern private-reference foundation: counter provenance
13a4aa3 full CI passed (49136438838). 0dd05a2 adds modern-counter-provenance.patch for host-side stepper epoch and geometry identity, invalidated on rotation-distance changes, direction changes, kinematics replacement and connect synchronization; native coordinate relabel and expected homing resync do not advance epoch. 1ae8a61 adds five mocked boundary tests; c2c77f8 integrates patch and tests into modern CI. New CI pending. This is not physical position feedback or proof of silent MCU reset detection. Private coordinate admission, motion isolation, counter snapshot enforcement, motor-enable continuity and publication remain to be implemented; no private motion API enabled. No hardware deployment or local EpicWolf tools executed.

### Modern private coordinate admission checkpoint
86c1d72 full CI passed (49136800646). 0937a23 adds modern-private-admission.patch: file-output-only CoreXY XY admission, configured envelope and pending-print checks, snapshot of public coordinates and participating motor counters/provenance, selected-axis invalidation, ordinary toolhead motion/position/extruder mutation gate, provenance check and fail-closed rejection. 4ce65ed adds four mocked admission tests; 86b0cb6 integrates into modern CI. New CI pending. No private movement or acceptance enabled. Direct stepper/force_move, G-code, virtual SD resume and motion-report isolation, motor-enable continuity, exclusive token-authorized movement, and publication remain pending. No physical deployment or local EpicWolf tools executed.

### Modern private-reference isolation checkpoint
d1c56a7 passed full CI (49137168483). ccd41cf adds modern-private-isolation.patch: ready-state G-code gate with emergency/status/restart exceptions, force_move and manual_stepper gates, virtual SD resume gate, and frozen public motion-report position with unavailable velocities during private/rejected references. fb281b7 adds two mocked regression tests for direct motion and telemetry. CI applies isolation after admission; new CI pending. No private motion or acceptance enabled. Direct low-level third-party APIs, motor-enable continuity, G-code integration tests, raw trapq/stepper diagnostic streams and rejection after actual movement remain to be addressed; no claim of complete isolation. No hardware deployment or local EpicWolf tools executed.

### Modern motor-enable continuity checkpoint
e9506f9 full CI passed (49137396438). 48e9c13 adds modern-enable-continuity.patch: native EnableTracking disable epoch incremented before callbacks, private reference captures participating motor enable provenance, rejects disabled participants and detects disable/re-enable or failed disable callbacks. ce2c2e8 adds four regression tests; 5070f64 integrates patch into modern CI. New CI pending. Logical host enable tracking does not prove physical holding torque or power continuity. Admission currently requires already-enabled participants; cold-start motor preparation, shared enable semantics, asynchronous driver enable completion and token-authorized movement remain integration work. No private motion or acceptance enabled, no hardware deployment or local EpicWolf tools executed.

### Modern token-authorized movement checkpoint
6e520e8 full CI passed (49137652798). fcab0f6 adds modern-private-motion.patch: explicit reference identity, selected-axis finite coordinate envelope, conservative minimum of configured homing/second/retract and toolhead speed limits, busy and failure latch, native move queue reuse, pre/post counter and enable provenance, file-output-only runtime gate, frozen public coordinates after rejection. e096d4f adds four mocked tests; 4894d2d integrates patch in CI. New CI pending. No native seek or release sequencing, acceptance or physical movement enabled. Actual native file-output movement integration, phase-specific speeds, raw motion report isolation, bounded asynchronous enable and cleanup still pending. No local EpicWolf tools executed or hardware deployment.

### Modern private seek and release checkpoint
9e18e3d full CI passed (49137931004). 0620440 adds modern-private-seek.patch: explicit native HomingMove owner, verified transaction opt-in, private coordinate reads and nonpublishing position updates, first/second seek and release sequencing, phase-specific speed limits, confirmed trigger set and per-stepper start/trigger/halt captures. fcb0193 adds mocked sequence and missing-trigger tests; e845869 integrates patch in CI. New CI pending. File-output-only, no coordinate acceptance or physical deployment. Remaining: real native file-output fixture, enforce capture continuity and release evidence, tighten internal release phase authorization and endpoint target constraints, handle raw diagnostic streams, integrate temporary current preparation where configured and verify full sequence using existing offline verifier. Exact coordinate comparison on private halt may need tolerance for CoreXY rounding; investigate using native fixture. Local EpicWolf tools not executed.
