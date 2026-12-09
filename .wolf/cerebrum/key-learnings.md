## Key Learnings

- Trigger and halt positions differ; coordinate resets must not erase displacement bookkeeping. Verify exact APIs in pinned sources.
- CoreXY motor displacement needs kinematic conversion; commanded steps are not physical feedback.
- Artsy's collision envelope is recorded in docs/SAFETY.md; initial endpoint detection can be false.
