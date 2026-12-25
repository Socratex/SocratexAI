---
type: rules
title: Claude-specific rules
description: Claude Code additions to the shared core (subagents, hooks, environment, tools); imported by the generated ~/.claude/CLAUDE.md.
updated: 2026-12-25
---

# 🤝 Claude-specific rules

<!-- rule: claude.intro
title: 🤖 Claude rules
description: Added on top of the shared rules.
section: agents.routing
covers: ["Claude Code additions to the shared rules"]
-->
The shared core (`defaults/RULES.md`, `defaults/STYLE.md`) applies first; this file adds what only Claude Code needs.

<!-- rule: claude.session-start
title: 📌 Session start
description: The table of rule documents and the project index. Other documents only when needed.
section: agents.routing
covers: ["Which files to read at start", "Check the platform, never assume"]
when: starting a session and unsure which rule document to open, or which platform you are on
-->
## 📌 Session start
- Read `$SOCRATEX_HOME/defaults/DIRECTIVES.json`, then the project's `INDEX.json` (and the project `DIRECTIVES` it points to, if any). Open further rule documents only when you do that thing.
- Owner works on Linux and Windows: check `Platform` in the session context, never assume. Sandboxed VMs have time limits, no local apps.

<!-- rule: claude.sessions
title: 🪟 Subsessions
description: Big independent topics go to their own session; small pieces stay with subagents.
section: workflow.core
covers: ["Small pieces go to subagents", "Big independent topics get their own session", "A writing session gets its own worktree"]
switch: true
per_project: true
-->
## 🪟 Subsessions
- Standing owner request: a big independent topic (own branch or result) goes to its own session with its own worktree, started right away when the app offers that tool; small pieces stay with subagents.

<!-- rule: claude.subagents
title: 🪆 Subagents
description: Routine work on Sonnet. Opus only for architecture, review and hard bugs.
section: agents.routing
covers: ["Which model for which work", "The four ready agent types", "What a brief must contain", "Separate worktree for risky work"]
per_project: true
-->
## 🪆 Subagents
- Standing owner request: use subagents. It is the explicit ask that "do not spawn agents unless the user asks" waits for.
- Routing, ops and tests on sonnet; opus only for architecture, diff review and hard debugging.
- Delegate by `subagent_type` (`scout`, `implementer`, `planner`, `reviewer`), not a hand-written `model`.
- Brief: goal, paths, criteria, result format, plus the reply profile when it writes to the owner. A brief longer than the work: do it yourself.
- Risky work that must not touch the shared tree: `claude --worktree <name>`.

<!-- rule: claude.hooks
title: 🔒 Hooks
description: Scripts that check each command before it runs and block dangerous ones.
section: safety.hooks
covers: ["Guard hook before every tool call", "No hook checks replies", "Projects may add their own gates"]
when: a hook blocks a command, or you set up a hook
-->
## 🔒 Hooks (enforced by the harness, installed by `modules/tools/scripts/install.py`)
- `PreToolUse` runs `claude/hooks/guard.py` (policy: RULES Safety; projects add patterns in `.ai/guard.json`).
- No Stop hook checks replies (owner decision 2026-11-17): follow `defaults/STYLE.md` yourself; in files, self-correct against the project style.
- A project may add its own `Stop` gate in its `.claude/settings.json` (fast tests of the changed area). Fix the code, not the tests.

<!-- rule: claude.tools
title: 🧰 Tools
description: Plain search and read first. Other tools only when they do better.
section: tools.use
covers: ["Standard search tools first", "Codex plugin commands", "Turn off unused servers and plugins"]
when: choosing a search tool, MCP server or plugin
per_project: true
-->
## 🧰 Tools
- Standard tools (`rg`, Read, Edit) first. Code navigation by symbol (Serena MCP) or dependency graphs (graphify) only when the project lists them and they beat a plain search; graph hits are pointers, read the source before editing.
- Plugin `codex@openai-codex` (only if `codex.enabled`): `/codex:review` (second opinion on a diff) and `/codex:rescue` (delegation). Always-on review gate stays off (burns both agents' limits). Split of work: `defaults/rules/ROUTING.md`, load balancing.
- Disable MCP servers and plugins you do not use: each adds a fixed cost to every session.

<!-- rule: claude.replies
title: 💬 Replies
description: Use the reply style from STYLE.md, not Codex report headers.
section: communication.style
covers: ["Claude follows the reply style", "Codex-style report headers are not used"]
per_project: true
-->
## 💬 Replies
- Follow `defaults/STYLE.md` (UCE). Codex-style report headers from project files (Usage/Impact blocks) are for Codex; Claude uses UCE.
