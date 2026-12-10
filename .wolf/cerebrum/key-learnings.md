## Key Learnings

- Trigger and halt positions differ; coordinate resets must not erase displacement bookkeeping. Verify exact APIs in pinned sources.
- CoreXY motor displacement needs kinematic conversion; commanded steps are not physical feedback.
- Artsy's collision envelope is recorded in docs/SAFETY.md; initial endpoint detection can be false.
- Both pinned CoreXY versions expose trigger and halt counters, but only current upstream exposes an XY clear API. The homing move end event is also missing on some exception paths. See docs/PHASE_1_FEASIBILITY.md.
- Codex CLI startup payloads can route EpicWolf sessions. Tool output replacement and rollout telemetry need separate adapters and native verification. See docs/CODEX_HOOK_COMPATIBILITY.md.
- Artsy's supplied motion files match legacy Klipper. The Z probe filters move events, but rail-begin and motor-off have broader effects. See docs/ARTSY_COMPATIBILITY.md.
- Native Klippy publishes forced position and homed state synchronously. An inward checked release can follow a recorded overrun, but partial arming can skip stop and partial TMC setup can skip restore. See docs/PHASE_2B_NATIVE_HOST.md.
- Interrupted endstop arming and partial TMC preparation can be fixed independently of verified homing. Native fork regressions and scope are in docs/PHASE_2C_MINIMAL_SUPPORT.md.
- A checked CoreXY bound passed per authorized move separates native motion accounting from homed-axis trust. Protect toolhead and motion_report status separately because motion_report reads the queue. See docs/PHASE_2D_PRIVATE_REFERENCE.md.
- Serialqueue and IFCNT acknowledge different layers. Live deadlines, per-MCU stop confirmation and a reset-aware capture epoch remain required. See docs/PHASE_2E_READINESS.md.
- Homing stop uses an opt-in host deadline and a one-shot query. A retired notification cannot complete a later operation. Live UART restoration and silent-reset provenance still gate hardware. See docs/PHASE_2F_CANDIDATE.md.

- Inventory fingerprints must account for ignored addon links and distinguish incomplete trees. See docs/PHASE_2G_ARTSY_INVENTORY.md.
- TMC2209 homing UART uses a separate deadline and verifies GCONF's affected bits after IFCNT. Write-only threshold fields cannot claim readback. See docs/PHASE_2G_TRANSPORT.md.
- A deployed MCU dictionary needs provenance beyond the boot log's version and command count. Direct trsync stop replies use the zero clock marker. See docs/PHASE_3A_ARTSY_STATIONARY.md.

- 2026-12-10: Artsy's primary retained dictionary passes every XY protocol role. Active metadata corroborates the artifact. BDsensor response handlers can register with names absent from the dictionary because legacy serial registration stores callbacks by name/OID without schema lookup. See docs/PHASE_3A_ARTSY_DEPLOYMENT_EVIDENCE.md.

- 2026-12-10: Artsy's original-host read-only UART gate passed with stable IFCNT and matching XY GCONF per the owner. The pinned Python 3.9 ARM64 environment needs a checksum-verified source wheel build for python-can 3.3.4. See docs/PHASE_3B2_ARTSY_CANDIDATE.md.

- 2026-12-10: Artsy has no Bubblewrap. Use an isolated off-device container for the remaining exact pre-identify load and retain existing native ARM64 evidence. The owner confirmed ShakeTune 66f5e32e4c8930afab278fcd898b47c227cc464c and byte-identical retained primary dictionaries. See docs/PHASE_3B2_ARTSY_OFF_DEVICE.md.

- 2026-12-10: Artsy's exact staged config passed off-device pre-identify loading with BDsensor and ShakeTune. Only the two accepted path fixes differ from the identified public ShakeTune package. Stationary startup and rollback require separate owner approval. See docs/PHASE_3B2_ARTSY_OFF_DEVICE.md.

- 2026-12-10: The Artsy stationary trial uses a detached systemd supervisor with an independent ExecStopPost rollback and a transient original-service fence. A missing candidate stop confirmation keeps the fence in place. See docs/PHASE_3C_ARTSY_STATIONARY_TRIAL.md.
