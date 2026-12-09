# EpicWolf foundation and Codex hook review

## Phase 0 evidence

The reviewed development head is `a8fb8fcb9f03362c601a71c6287b5f1b48c86b40`. At import commit `8845733`, the complete `.wolf` and `.claude` Git tree IDs match EpicWolf's `e2d446b76b97a2f88a41f261a5796964dc3df68a`. The current hook and tool subtrees and the complete `.claude` tree still match. The preserved README and AGPL license blobs also match, with project-specific Wolf records layered on top. The license boundary remains as documented in [LICENSING.md](LICENSING.md).

- The [development push](https://github.com/PJawZK/Klipper-Verified-Homing/actions/runs/48289479357) and [Phase 0 PR checks](https://github.com/PJawZK/Klipper-Verified-Homing/actions/runs/48289494753) concluded successfully at the reviewed head. CI uses Node 22. [Phase 0 PR #1](https://github.com/PJawZK/Klipper-Verified-Homing/pull/1) remains a draft.
- Local Node 24.22.3 ran `node .wolf/tools/bootstrap.js`, `node .wolf/tools/wolf_guard.js` and `node --test .wolf/tools/wolf_bug.test.js .wolf/hooks/*.test.js`. All 31 tests passed, with zero skipped. The workflow's tracked-derived-state check passed.
- The previous [development run](https://github.com/PJawZK/Klipper-Verified-Homing/actions/runs/48289316292) failed at the guard. On a clean `git archive d7b01dd` extraction, bootstrap followed by guard reproduced the missing JSONL shard error. The subsequent commit added the empty frozen shard and the rerun passed. The old hosted logs were inaccessible, so the exact error text was verified locally.

## Compatibility findings

The local CLI reports `codex-cli 0.172.0-alpha.2` and an enabled stable `hooks` feature. The [matching Codex release source][codex] is pinned at `3abf31016e5dce07567454292571151829135df0`. That describes the CLI contract, while dispatch, trust and environment in the managed Cloud session still need a native smoke test.

| Path | Evidence and candidate handling |
| --- | --- |
| Startup | The [SessionStart input][startin] carries `session_id`, `cwd`, a nullable transcript and a source including startup/resume/clear/compact/fork. The [output schema][startout] accepts EpicWolf's `hookSpecificOutput.additionalContext`. An isolated fixture invoked bootstrap and then the existing start script with schema-shaped JSON, `CODEX_PROJECT_ROOT` and a null transcript. Startup and resume emitted context and reused one Wolf identity. A disabled fixture emitted nothing and created no new session. This tests the scripts, not Codex event delivery. |
| Shell, reads and writes | The pinned CLI reports unified shell events as [Bash][shell], including results tied to the original tool call. [apply_patch][patch] passes a patch command rather than one `tool_input.file_path`. Shell-based reads/writes may touch multiple paths. A Claude Read/Write matcher does not cover them. Test structured response shapes, working directory, multi-file patch handling and deferred shell completion before enabling any tool adapters. |
| Output | Codex's [PostToolUse output schema][post] exposes `updatedMCPToolOutput`, whereas `.wolf/hooks/post-bash.js` emits Claude's `updatedToolOutput`. Treat shell output as intact and use context-only behavior if a future adapter is tested. Preserve failure output and exit status. |
| Lifecycle and telemetry | The [Codex event list][events] has `PreCompact`, `PostCompact`, `Stop` and `SessionEnd`, with no `PostToolBatch` equivalent in this release. `Stop` is a turn event and carries `stop_hook_active`; test reentry and avoid duplicate handoff or ledger writes. Claude's attachment records and `message.usage` parser do not match Codex's [rollout event shape][rollout]. Do not commit inferred usage or publish raw payloads or transcripts. |

Keep the explicit lifecycle in [CODEX.md](CODEX.md). For a future opt-in integration, start with a separate Codex `hooks.json` and a root-aware SessionStart adapter, scoped by the repository's trust configuration. Run bootstrap before invoking EpicWolf, route on the stable Codex session key, and leave the Claude hook configuration in place. Validate fresh start, resume, clear, fork, compaction, nested working directories, separate subagent identity, shutdown, read-only mode and concurrent sessions in a disposable local CLI project before attempting the same in Cloud. Expand only after checking actual sanitized event shapes and verifying the expected effects. This review adds no automatic hook wiring.

[codex]: https://github.com/openai/codex/commit/3abf31016e5dce07567454292571151829135df0
[startin]: https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/hooks/schema/generated/session-start.command.input.schema.json
[startout]: https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/hooks/schema/generated/session-start.command.output.schema.json
[shell]: https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/core/src/tools/handlers/unified_exec.rs#L131-L148
[patch]: https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/core/src/tools/handlers/apply_patch.rs#L409-L417
[post]: https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/hooks/schema/generated/post-tool-use.command.output.schema.json
[events]: https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/protocol/src/hooks.rs#L8-L38
[rollout]: https://github.com/openai/codex/blob/3abf31016e5dce07567454292571151829135df0/codex-rs/rollout/src/tests.rs#L56
