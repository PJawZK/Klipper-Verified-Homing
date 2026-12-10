# STATUS — Klipper Verified Homing

_Updated 2026-12-10_

## 🚀 Next quest

- One attended stationary attempt with the bounded ready-queue drain check. Physical proof of autonomous bidirectional homing remains gated on a stationary pass and verified rollback.

## Context

- The 14:59 UTC report aborted before service changes. EBB36 was clean. The primary MCU had two 10-byte ready-queue samples amid advancing, matched sequence counters.
- The worker now requires an observed drain with fresh acknowledgements instead of treating identical queue sizes as proof of a stalled queue.
