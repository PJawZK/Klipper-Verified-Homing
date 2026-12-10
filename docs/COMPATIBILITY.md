# Compatibility

Target A: Artsy's customized Klipper v0.12.0-302-g87ac69363-dirty-20240922_161642-Artsy (owner-reported); selected local files reviewed in Phase 1B. Target B: current upstream Klipper at the Phase 1 pin. Runtime behavior remains untested on both targets.

Compare host Python interfaces, MCU position tracking, driver lifecycle, kinematic bounds, homed-state APIs and macro integration. Record exact refs and test evidence. Unsupported versions must fail safely. Moonraker integration is optional and later; no fork modifications needed initially.

The [Phase 1 source review](PHASE_1_FEASIBILITY.md) pins and compares the upstream and clean legacy interfaces. Runtime and Artsy's dirty build remain unverified. Review provisional homed-state isolation and recovery before live implementation.

Phase 1B verified the supplied Artsy motion and TMC files against the clean legacy pin. The BDsensor extension and Artsy macros require separate native compatibility checks, and the archive does not establish full installed-source identity. See [Artsy compatibility and the offline proof](ARTSY_COMPATIBILITY.md).

[Phase 2B native host results](PHASE_2B_NATIVE_HOST.md) verify the two public pins in MCU file-output mode, with an optional legacy Artsy callback fixture. Both pins publish provisional coordinates under the existing toolhead path and can skip driver cleanup after partial setup. A standalone live command remains gated.

[Phase 2C](PHASE_2C_MINIMAL_SUPPORT.md) tests separate experimental homing-cleanup patches based on each public pin. The normal host G28 paths pass in file-output mode. Provisional-coordinate isolation remains a live integration blocker, including on patched legacy Artsy-compatible host interfaces.

[Phase 2D](PHASE_2D_PRIVATE_REFERENCE.md) demonstrates the full scoped sequence on both experimental pins in Klippy file-output mode. Physical transport, safety bounds and deployment remain separate gates.

[Phase 2E](PHASE_2E_READINESS.md) extends hardware-free lifecycle and readiness coverage. Live transport deadlines, capture-epoch propagation and Artsy's deployed host identity remain open.

[Phase 2F](PHASE_2F_CANDIDATE.md) adds an isolated endpoint observer and a host inventory procedure. Live admission remains gated on UART restoration, deployed identity and transport/provenance evidence.

[Phase 2G](PHASE_2G_ARTSY_INVENTORY.md) compares Artsy’s supplied inventory with the legacy baseline and earlier configuration archive. It records unresolved linked add-ons and deployment gates.

[Phase 2G transport](PHASE_2G_TRANSPORT.md) supersedes Phase 2F’s unbounded TMC2209 homing transport finding for the experimental pins. Physical compatibility remains gated.

[Phase 3A](PHASE_3A_ARTSY_STATIONARY.md) documents passive firmware-dictionary collection, separate candidate preparation, rollback and stationary validation. No Artsy deployment is authorized.
