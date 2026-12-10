# Agent instructions

Read .wolf/SHARDS.md, .wolf/OPENWOLF.md, .wolf/STATUS.md and all five .wolf/cerebrum sections before work. Read docs/REQUIREMENTS.md, docs/SAFETY.md and the relevant test plan. SHARDS.md governs EpicWolf bookkeeping. Product requirements and owner instructions govern implementation; resolve conflicts explicitly.

Run node .wolf/tools/bootstrap.js at session start. Use wolf_bug.js search before fixing known defects, append real bugs with the tool, and follow shard protocol. Never commit derived state or run openwolf update. At handoff record done/next/context per protocol; do not claim unrun tests. Run bootstrap, wolf_guard and the Node test suite before opening a PR. If automatic Codex hooks are unavailable, do these steps explicitly; do not invent session identifiers or token data.

Current phase: foundation review then read-only source feasibility analysis. Do not implement motion-control code until approved. Never execute physical printer movements, SSH to printer, deploy, change live configuration, merge PRs, or change forks without explicit owner approval.

Keep official Klipper/Moonraker files unmodified for standalone operation. Reuse existing parameters and primitives. No duplicated motion configuration without documented need. No MCU changes or runtime Node dependency. No silent fallback after verification fails. Fail closed; do not equate step counts with physical feedback.

Use feature branches from development and draft PRs; report exact commits, commands, results, limitations, and next acceptance gate. Never publish credentials, local network details, or raw private diagnostics. Keep EpicWolf attribution and license separate; consult docs/LICENSING.md before adding runtime code.

For any remaining owner-run Artsy preparation or diagnostics, provide exactly one self-contained copy-paste Bash command block for JZ-Main (Fedora x86_64). Automate SSH, checks and report collection in that block. Write an upload-ready report or private archive to the JZ-Main desktop and never ask the owner to copy terminal output. Reuse accepted evidence and skip completed stages. Keep private details out of Git and require separate authorization for stationary startup or physical motion.

For authorized Artsy development sessions, display physical clearance and emergency power-cutoff checks before connecting. SSH password entry is session readiness. Do not add typed approval phrases or use sudo solely to solicit confirmation. Require an explicit action selection for every experimental movement, and collect one private desktop report for the entire session.
