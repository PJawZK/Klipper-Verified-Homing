# STATUS — Klipper Verified Homing

_Updated 2026-12-09_

## 🚀 Next quest

- Review the upstream private homing transaction and cleanup proposal in docs/PHASE_2B_NATIVE_HOST.md. Prove native isolation and fail-closed behavior before a live command.

## Context

- Both pinned native hosts exposed provisional state and skipped cleanup on partial setup. Legacy host invalidation preserved enable flags, with no physical torque evidence.
- The offline proof now verifies bounded release, overrun and transition failures. CI exercises both public pins; Artsy callbacks remain optional.
- Hardware acceptance remains owner-controlled. Confirm contacts, stopping allowance and safe corridor before any staged test.
