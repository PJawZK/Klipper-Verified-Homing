# epicwolf

A blank, batteries-included startup project carrying **epicwolf** — a hardened,
multi-machine fork of [OpenWolf](https://openwolf.com) (cytostack/openwolf), the
project-memory and context toolkit for coding agents (Claude Code, Codex,
OpenCode). Clone this repo (or copy its `.wolf/` + `.claude/` into your repo) and
your agents get persistent project memory, an auto-maintained codebase index, a
sharded bug log that merges cleanly across machines, token accounting, and
session handoffs — with zero API calls, zero telemetry, everything in plain
files inside your repo.

The hook stack and tooling here come from a real firmware repository that runs
3–5 concurrent agent machines against one shared git history. Everything that
made that setup merge cleanly and recover from every failure mode is baked in.

---

## What you get

```
.wolf/
├── SHARDS.md            the operating protocol (the truth — read this)
├── OPENWOLF.md          the agent-facing protocol (stock-compatible naming)
├── config.json          feature toggles (anatomy, token audit, cerebrum, …)
├── STATUS.md            lean live status: "## 🚀 Next quest" + "## Context" only
├── anatomy-seed.json    curated codebase index seed (blank — grows as agents read)
├── cerebrum/            shared project knowledge, 5 section files:
│                        user-preferences / key-learnings / do-not-repeat /
│                        decision-log / project-rules
├── buglog/              THE bug log — append-only per-session JSONL shards
├── status/done/         one file per completed milestone
├── handoffs/            one handoff file per session (done / next quest / context)
├── session-memory/      one semantic summary line per milestone, per session
├── session-ledgers/     per-session token telemetry
├── hooks/               the full hook stack, vendored + patched (committed)
└── tools/               repo-owned shard tooling + tests
.claude/
├── settings.json        wires 8 hook events to .wolf/hooks/*.js
├── commands/handoff.md  the /handoff skill
└── skills/openwolf/     the agent-facing operating skill
```

Derived, machine-local, never committed: `.wolf/buglog.json` (rebuilt view),
`.wolf/anatomy.md`, `.wolf/anatomy-index.json`, `.wolf/hooks/sessions/`,
`.wolf/hooks/session-identities/`. Runtime state regenerates itself.

## What the system does, day to day

- **Session identity** — every agent session gets a stable
  `SESSION-<hostname>-<uuid>` ID (reused across hooks, resume and compaction;
  subagents get their own). All bookkeeping lands in per-session files.
- **Anatomy** — as agents read files, an index of path → description is built
  (machine-local), so future sessions can ask "what is this file" without
  opening it. A curated `anatomy-seed.json` seeds fresh clones.
- **Cerebrum** — agents record what would trip a future session: your stated
  preferences, non-obvious conventions, past mistakes (do-not-repeat),
  decisions. Updated in place, linted by `wolf_guard.js`.
- **Buglog** — real defects get `BUG-<hostname>-<id>` records (search before
  fix; recurrences are event lines, not duplicates). Sharded per writer
  session, so N machines can merge to git with zero conflicts by construction.
- **Handoffs** — `/handoff` writes done/next-quest/context per session;
  finished milestones get their own file under `status/done/`; `STATUS.md`
  stays two sections tall forever.
- **Token accounting** — per-session JSON ledgers, idempotent, no shared
  counters to merge; `node .wolf/hooks/ledger.js` reports combined usage.

## Requirements

- Node.js **20+** (the hook stack is plain Node ESM). Bug-log full-text search
  uses `node:sqlite` on 22.5+ and falls back to a simpler matcher below that.
- A git repository (the wolf tree lives at the repo root, paths are
  repo-relative regardless of agent cwd).
- Claude Code for the hook wiring as shipped (`.claude/settings.json`). For
  Codex/OpenCode, point their hook config at the same `.wolf/hooks/*.js`
  scripts — upstream OpenWolf documents the per-agent hook events.

## Start a project with it

```bash
git clone https://github.com/ggurov/epicwolf.git your-project
cd your-project
rm -rf .git && git init && git add -A && git commit -m "init: epicwolf startup"
# ... add your code, then start a Claude Code session in the repo
```

The first agent session will:
1. run `.wolf/tools/bootstrap.js` (rebuilds the derived buglog view, seeds
   anatomy from the blank seed — nothing to do),
2. assign itself a `SESSION-<hostname>-<uuid>` and print the paths it will use,
3. start filling `anatomy.md`, `handoffs/`, `session-memory/` as you work.

Then just work. The two habits that matter:

- end sessions with `/handoff` (one lean file; milestones also go to
  `status/done/`),
- log real bugs with the tool, not by hand:

```bash
node .wolf/tools/wolf_bug.js append --file src/api.py \
  --error "500 on empty payload" --root-cause "json.loads(None)" \
  --fix "guard + 400" --tags api,validation
node .wolf/tools/wolf_bug.js search "empty payload"
node .wolf/tools/wolf_bug.js id          # mint the next BUG-<host>-<crc32>
node .wolf/tools/wolf_guard.js           # lint after editing .wolf/cerebrum/
node --test .wolf/tools/wolf_bug.test.js .wolf/hooks/*.test.js
```

Prefer editing `.wolf/cerebrum/` by hand? Fine — one `## Title` header per
file, update in place, no duplicate headers; `wolf_guard.js` checks it.

**Read-only mode**: touch `.wolf-disable` at the repo root and every hook goes
silent — useful for archiving a repo or letting an agent read history without
writing memory.

## How epicwolf differs from regular (stock) OpenWolf

epicwolf started as stock OpenWolf 2.x installed by the `openwolf` CLI and
diverged where multi-machine reality disagreed with it. The differences, in
order of consequence:

| # | Stock OpenWolf | epicwolf |
|---|---|---|
| 1 | CLI-managed: `openwolf init` writes hooks into your project; `openwolf update` refreshes them from the npm package | **Repo-owned vendored hooks** committed at `.wolf/hooks/`, locally patched (grep `LOCAL PATCH`). No global install, fresh clones just work; `openwolf update` is retired and its in-hook advice is patched out. Recovery from any corruption is `git checkout -- .wolf .claude/settings.json` |
| 2 | Single shared files everyone appends to: `buglog.json`, `cerebrum.md`, `memory.md`, one growing `STATUS.md` — concurrent machines collide on every merge | **Shard protocol** (`.wolf/SHARDS.md`): per-session append-only JSONL bug shards, one file per milestone, per-session memory/ledger/handoff — git merges are file additions, **zero conflicts by construction** |
| 3 | Derived state tracked in git (the single buglog/anatomy files) | **"Derived + committed" banned.** `buglog.json`, `anatomy.md`, `anatomy-index.json` are machine-local, gitignored, rebuilt by `bootstrap.js` at session start (~8 ms). This class caused every manual merge in the parent repo's history |
| 4 | One `cerebrum.md` | **Five curated section files** (`user-preferences`, `key-learnings`, `do-not-repeat`, `decision-log`, `project-rules`) — duplicate headers and cross-machine append conflicts within one giant file cannot happen |
| 5 | Growing `STATUS.md` | **Lean `STATUS.md`** (`## 🚀 Next quest` + `## Context`, parser-anchored) plus one file per finished milestone under `status/done/` |
| 6 | Hooks fail soft (exit 0 on error) | **Repo tools fail loud** (`bootstrap.js` exits non-zero), plus `wolf_guard.js` lint (shard grammar, duplicate ids, LF-only shards, stale derived view) and a `node --test` suite |
| 7 | CLI subcommands: `openwolf find`, `openwolf dashboard`, `designqc`, … | Retired here. `find` is replaced by committed guides + the anatomy seed + grep; `wolf_bug.js search/stats` replace CLI bug search; the ledger report is `node .wolf/hooks/ledger.js` |
| 8 | (2.x dropped it) | **`.wolf-disable` read-only mode** restored — one file silences all writes, hooks included |

What is untouched: the agent-facing protocol shape (paths, cerebrum semantics,
anatomy, token discipline), the hook events, the config file format. Stock
OpenWolf documentation at [openwolf.com](https://openwolf.com) still explains
the concepts; when the two disagree, `.wolf/SHARDS.md` wins in this tree.

## Provenance and license

The hook stack is vendored from [cytostack/openwolf](https://github.com/cytostack/openwolf)
(upstream, AGPL-3.0) with local patches marked `LOCAL PATCH` in the sources;
the shard tooling under `.wolf/tools/` and all documentation here are repo
code. This template is therefore AGPL-3.0 as well — see `LICENSE`. If upstream
ever adopts the shard protocol natively, the vendored tree can be rebased onto
it; until then this repo is self-contained and update-immune.
