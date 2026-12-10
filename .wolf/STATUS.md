# STATUS — Klipper Verified Homing

_Updated 2026-12-10_

## 🚀 Next quest

- Review the report from the improved stationary trial block. If a button gate persists, establish its safe idle state before any host switch. Prioritize a separately authorized first sensorless homing experiment after stationary startup and rollback pass.

## Context

- The accepted staged manifest passed. The owner report stopped at original-host button state before service changes.
- The accepted HBB config includes homing and heating actions on logical release. The next report identifies every key and other failing status gates. The trial remains fail-closed.
- The snapshot waits briefly for the first MCU statistics callback after Klippy reports ready. It stops immediately on an unsafe value.
