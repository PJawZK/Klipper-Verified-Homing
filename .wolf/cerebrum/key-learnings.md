## Key Learnings

- Trigger and halt positions differ; coordinate resets must not erase displacement bookkeeping. Verify exact APIs in pinned sources.
- CoreXY motor displacement needs kinematic conversion; commanded steps are not physical feedback.
- Artsy's collision envelope is recorded in docs/SAFETY.md; initial endpoint detection can be false.
- Both pinned CoreXY versions expose trigger and halt counters, but only current upstream exposes an XY clear API. The homing move end event is also missing on some exception paths. See docs/PHASE_1_FEASIBILITY.md.
- Codex CLI startup payloads can route EpicWolf sessions. Tool output replacement and rollout telemetry need separate adapters and native verification. See docs/CODEX_HOOK_COMPATIBILITY.md.
- Artsy's supplied motion files match legacy Klipper. The Z probe filters move events, but rail-begin and motor-off have broader effects. See docs/ARTSY_COMPATIBILITY.md.
