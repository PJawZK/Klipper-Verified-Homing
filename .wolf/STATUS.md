# STATUS — Klipper Verified Homing

_Updated 2026-12-10_

## 🚀 Next quest

- The latest Phase 4A trial ended with the original host fenced again. Supervised original-host recovery comes first. Independently review and validate the observer-only bounded UART admission fix before another separately approved seek.

## Context

- The latest physical run confirmed native XY enable completion, then failed on UART contention in current preparation before the seek. Restoration could not be confirmed, the candidate shut down, and the original host remained fenced in the report. The 119.25 mm ceiling stays unchanged.

- The next retry stopped in preflight before service changes, with an unprivileged command timeout and no motion. The follow-up improves operation reporting and bounds a cheaper staged Git scan separately.

- The 17:49 UTC read-only verification confirmed a new host boot, original Klippy ready alone, Moonraker connected, candidate and supervisor inactive, and both runtime fences absent. Recovery did not validate the experimental seek.

- The owner observed positive-Y motion that stopped short. The candidate log shows the driver enable callback entering lookahead flush during a native drip move, followed by a stepcompress invalid sequence and shutdown. Counter provenance changed, trigger and halt counters were unavailable, and MCU stop and UART restoration were unconfirmed. The candidate stopped and the report ended with the original host inactive and fenced. The logged requested position is not physical travel. Keep the 119.25 mm ceiling unchanged pending recovery and fault review.

- The first Phase 4A trial aborted before the seek because HBB idle-side scripts hit the observer command guard. The owner observed no motion. The original host and Moonraker recovered. Review the narrow callback fix before another authorized seek.

- Candidate passed stationary checks with owner observation. Original-host recovery was independently confirmed. Repeat stationary validation is unnecessary.
- The owner selected positive Y and plans visual recentering only between independent runs. The combined bidirectional run must need no manual repositioning between seeks.
- The 75 mm/s, SGTHRS 130 and 0.7 A settings remain the reviewed references. A longer seek needs separate physical containment evidence and execution approval.
