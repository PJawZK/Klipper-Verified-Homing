# Codex workflow

Use the primary repo in Codex cloud or local CLI. Reference forks read-only; fetch pinned sources where permitted. Do not grant printer access. Node 20+ for EpicWolf (CI uses 22); no Node dependency for printer runtime.

The imported hooks are Claude Code hooks; automatic Codex event wiring is NOT configured or verified. Until a dedicated compatibility task establishes event payloads, use explicit lifecycle commands in AGENTS.md. Do not blindly map Claude payloads to Codex hooks.

Start: read AGENTS.md and Wolf protocol/status/cerebrum, then:
```sh
node .wolf/tools/bootstrap.js
```
Before PR:
```sh
node .wolf/tools/bootstrap.js
node .wolf/tools/wolf_guard.js
node --test .wolf/tools/wolf_bug.test.js .wolf/hooks/*.test.js
```
Follow SHARDS.md for handoff and bug records. Do not fabricate token usage or commit derived files.

## First task after foundation approval
Read-only source feasibility investigation. Pin upstream and legacy 87ac69363, request sanitized actual Artsy modifications if missing. Map HomingMove, StepperPosition, CoreXY and TMC virtual-endstop lifecycle, trigger/stop bookkeeping, coordinate resets, state invalidation, bounds and homing_override. Determine whether standalone extra can safely implement both directions without changing core. Document API differences, unknowns, proposed minimum settings and test strategy with file/line references. Draft PR only; no production motion code, deployment, fork changes or merge.

## Review records

See [Phase 0 and Codex hook compatibility](CODEX_HOOK_COMPATIBILITY.md) and the [pinned Phase 1 feasibility findings](PHASE_1_FEASIBILITY.md). Continue with the explicit lifecycle and use a generated launcher token when the host supplies no stable routing key, as documented in [OpenWolf's session protocol](../.wolf/OPENWOLF.md).
