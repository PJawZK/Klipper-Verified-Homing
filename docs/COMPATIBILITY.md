# Compatibility

Target A: Artsy's customized Klipper v0.12.0-302-g87ac69363-dirty-20240922_161642-Artsy (owner-reported); actual local files not yet supplied for this project. Target B: current upstream Klipper at the Phase 1 pin. Runtime behavior remains untested on both targets.

Compare host Python interfaces, MCU position tracking, driver lifecycle, kinematic bounds, homed-state APIs and macro integration. Record exact refs and test evidence. Unsupported versions must fail safely. Moonraker integration is optional and later; no fork modifications needed initially.

The [Phase 1 source review](PHASE_1_FEASIBILITY.md) pins and compares the upstream and clean legacy interfaces. Runtime and Artsy's dirty build remain unverified. Review the sanitized Artsy delta, provisional homed-state isolation and recovery before implementation.
