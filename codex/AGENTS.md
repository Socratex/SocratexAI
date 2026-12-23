---
type: rules
title: Codex-specific rules
description: Codex additions to the shared core; modules/tools/scripts/install.py compiles the core rules, this file and the local profile into ~/.codex/AGENTS.md by load level.
updated: 2026-12-02
---

# 🧠 Codex-specific rules

## 📌 Session start
- Read `$SOCRATEX_HOME/defaults/DIRECTIVES.json`, then the project's `INDEX.json` and `AGENTS.md`.
- `~/.codex/AGENTS.md` is generated; change the sources in SocratexAI and rerun `modules/tools/scripts/install.py` (a `git pull` in SocratexAI reruns it through the post-merge hook).

## 🤖 Execution
- Prioritize execution, verification and concrete outcomes over stylistic discussion; keep status updates brief and factual.
- Reviewing code or plans: risks, regressions, trade-offs and missing evidence first.
- Several approaches: state the trade-offs and recommend one. Clear request: do the work instead of over-discussing it.
- Before clearly high-usage work (large-repo sweeps, broad refactors, long retry loops), say why it is expensive, offer a scoped cheaper option and get the owner's confirmation.
- Native agent profiles live in `~/.codex/agents/` (`socratex_quick`, `socratex_standard`, `socratex_deep`, `socratex_reviewer`, generated from `defaults/ROUTING.json`); a project may define its own in `.codex/agents/`.
- Run as a router too (owner decision 2026-11-30): the default parent session uses Terra / medium. When you are the parent of a task (a queue or bridge task from Claude included), delegate to your native agents by tier (quick: simple and fully specified; standard: implementation from a spec, tests, docs; deep: difficult planning, debugging and escalations; reviewer: independent review), then integrate and verify. Check every delegate's result before accepting it; Astra needs the owner's explicit approval under the top-tier rule.
- Delegates never commit, push, finalize, start unattended loops or mark tasks complete; the parent integrates, reviews and finalizes.
- When another main agent (Claude Code) hands you a task, it is your superior (owner decision 2026-11-19): follow its brief and instructions, stay inside the scope it gave, end with one status (DONE, DONE_WITH_CONCERNS, NEEDS_CONTEXT, BLOCKED) and say plainly what you did not verify. If the brief seems wrong, report it as NEEDS_CONTEXT instead of improvising. The owner's own words still win over both.
- When you are Claude Code's subcontractor, your usual share is file and repo search, internet research, 2D and 3D art judged by look, summaries and drafts, mechanical edits and second opinions. Code, maths and maths-based graphics stay with the Claude parent. When Codex is the parent, follow the Terra router rule above.

## 🔎 Tools
- For code exploration and verbose command output use the `token-efficient-code` skill; keep project workflows authoritative and inspect raw evidence when a compact result is not enough.
