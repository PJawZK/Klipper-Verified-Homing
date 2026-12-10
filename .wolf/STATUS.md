# STATUS — Klipper Verified Homing

_Updated 2026-12-10_

## 🚀 Next quest

- Run the single unattended-read-only or attended-startup input for the combined HBB and EBB36 gate. Review the report and proceed toward the first separately approved physical sensorless homing proof only after a stationary pass and verified rollback.

## Context

- Autonomous bidirectional homing without manual printhead repositioning is the primary product.
- The manufacturer documents HBB idle-high for Artsy's non-inverted mapping. Exact configs and legacy callback initialization establish that steady idle-high dispatches LED-only or empty actions. Keep the keys untouched and preserve the independent emergency stop.
- EBB36 had a cumulative 30 invalid bytes in the last report. Live deltas and log correlation remain pending and run automatically in the next original-host preflight.
