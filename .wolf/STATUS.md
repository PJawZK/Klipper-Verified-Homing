# STATUS — Klipper Verified Homing

_Updated 2026-12-10_

## 🚀 Next quest

- Collect the latest trial report with the current launcher in COLLECT mode. Require a live read-only confirmation that the original Klippy is ready alone and Moonraker reconnected before another stationary trial. Physical proof remains gated.

## Context

- The 15:07 UTC report passed preflight, then recorded BlockingIOError during candidate and rollback verification. Original unit start completed, but ready was not confirmed.
- Reproduced Linux AF_UNIX connect-time EAGAIN under Python 3.9. The supervisor now treats that specific condition as pending within existing readiness budgets.
