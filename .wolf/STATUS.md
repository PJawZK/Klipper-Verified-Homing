# STATUS — Klipper Verified Homing

_Updated 2026-12-10_

## 🚀 Next quest

- Prepare approval for the first single-endpoint physical observation toward autonomous bidirectional homing. Use docs/PHASE_4A_ARTSY_PHYSICAL_PROOF.md to establish a safe as-is pose, contact clearance, search/stopping bounds and live admission. No motion is authorized.

## Context

- Candidate passed both stationary checks and the owner independently confirmed no unexpected actuation. Original host recovery was confirmed later. The recorded supervisor result remains rollback-unconfirmed because its first HBB snapshot showed the initial default.
- The rollback verifier now waits within the existing telemetry deadline for a just-started original host's HBB initial state to settle. The live-motion restriction is unchanged.
