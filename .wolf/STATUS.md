# STATUS — Klipper Verified Homing

_Updated 2026-12-10_

## 🚀 Next quest

- Phase 4A is one attended native positive-Y seek. The one-shot observer is implemented. Independently review the implementation and confirm the accepted 119.25 mm command ceiling against the clear swept path and no-trigger contact exposure. Obtain separate owner execution approval before delivering the pinned input.

## Context

- The first Phase 4A trial aborted before the seek because HBB idle-side scripts hit the observer command guard. The owner observed no motion. The original host and Moonraker recovered. Review the narrow callback fix before another authorized seek.

- Candidate passed stationary checks with owner observation. Original-host recovery was independently confirmed. Repeat stationary validation is unnecessary.
- The owner selected positive Y and plans visual recentering only between independent runs. The combined bidirectional run must need no manual repositioning between seeks.
- No live motion or configuration changes. The 75 mm/s, SGTHRS 130 and 0.7 A settings are audited references. The selected ceiling is one third of the original native search. Physical containment and execution approval remain open.
