# Phase 4A one-shot Artsy observer

- Done. Implemented the bounded 119.25 mm Y+ observation through native HomingMove, with one-use admission, exact driver restoration, counter evidence, Y invalidation and detached supervisor rollback. The temporary source patch is pinned to the reviewed legacy baseline and applies only to the staged candidate.
- Verified. Simulated UART and RPC failures and supervisor rollback. The native file-output fixture exercised ordinary homing, the observation-only scope, an injected missing trigger and the full observer with simulated UART acknowledgement. No Artsy access, service activation or motion.
- Next. Independently review this code, confirm physical containment for a missed trigger, then provide the one pinned JZ-Main input for separate attended execution approval.
