---
type: rules
title: AI model routing and feedback loop
description: Which model and effort to use, when to delegate or escalate, risk-based verification and the outcome log.
updated: 2026-12-16
---

# 🤖 AI model routing

<!-- rule: routing.intro
title: 🤖 Routing source
description: defaults/ROUTING.json says which model does which work. A project can override it.
section: agents.routing
covers: ["Where the routing setup lives", "How agent files mirror it"]
-->
Source of truth: `defaults/ROUTING.json` (mirrored by `claude/agents/*.md` and `codex/agents/*.toml`, checked by `modules/tools/scripts/tests`). A project overrides tiers with the config key `routing.tier_overrides` (the one path; `.ai/ROUTING.json` is deprecated, `sox project check` warns). Aliases, not pinned model IDs.

<!-- rule: routing.principles
title: 🧭 Routing principles
description: A strong model plans, a cheaper one does the work, a script or test checks it.
section: agents.routing
covers: ["Plan expensive, run cheap, check by script", "Cheapest model that passes", "Move up only on evidence", "Review in a separate context", "Main session only routes"]
-->
## 🧭 Principles
- Plan once with the expensive tier, execute with the cheaper tier, verify with a deterministic gate before trusting the result.
- Send predictable, well-specified steps to the cheapest tier that passes the gate; escalate only the ambiguous remainder.
- Escalate on evidence: a failed gate or a blocked report moves the task one tier up with the evidence; after two failed attempts on a tier, stop and move up or ask the owner.
- Review runs in a separate context from the implementation.
- The session is a router (owner decision 2026-12-16; replaces ALWAYS delegates of 2026-11-20, which made subagents 46% of the cost): it plans, integrates and verifies, and delegates by cost rather than by habit. Delegate when the work needs more than about 5 tool calls, produces big or unknown-size output (logs, tests, wide search, big diffs), is independent and can run in parallel, or needs another tier (plan, review). Why it pays: the router carries about 130-180k tokens of context, so every router turn is rent on all of it, while a fresh subagent context is small. Why it can lose: each subagent pays its own start (tools, rules) and its handoff can drop detail. Do it yourself: answering the owner, edits in known files, 1-5 tool calls, a brief longer than the work, the finalizer and commit. One subagent per task, not per step; continue it with SendMessage instead of starting a second one; its report is at most 20 lines (no dumps, no full file contents). Log reading: `logdig.py` first, `scout` only for many logs or cross-file questions (`defaults/rules/WORKFLOW-DETAILS.md`). One level of delegation, exact ownership, no full-history forks.
- Watch the mix: high or top tier above about 15 percent of tasks means routing is too conservative.

<!-- rule: routing.tiers
title: 🪜 Model tiers
description: A table of which Claude and Codex model to use for what.
section: agents.routing
covers: ["Cheap, standard, high and top models", "What each level is used for", "Claude and Codex equivalents", "How to brief a subagent", "Status a subagent must report", "Retry on a stronger model"]
requires: ["routing.core"]
-->
## 🪜 Tiers
| Tier | Claude | Codex | Use for |
| --- | --- | --- | --- |
| cheap | haiku (`scout`) | Luna / medium (`socratex_quick`) | search, fact gathering, mechanical edits, log summaries |
| standard | sonnet (`implementer`, router session) | Terra / medium (`socratex_standard`, router session) | implementation, docs and tests from a spec, queue tasks |
| high | opus (`planner`, `reviewer`) | Sol / high (`socratex_deep`, `socratex_reviewer`) | plans, architecture, unclear requirements, independent review, hard debugging, escalations |
| top | none by default | Astra | only after owner approval, see below |

- Claude: the router session stays on sonnet; opus runs as a subagent or a separate session. Delegate through `subagent_type`, not a hand-written `model`.
- Codex: the default parent router stays on Terra / medium and delegates simple work to Luna, standard implementation to Terra, and difficult planning, debugging, escalations and independent review to Sol / high. The parent integrates and verifies the results; Astra requires owner approval under the top-tier rule.
- Role mapping across products: Haiku → Luna, Sonnet → Terra, Opus → Sol; the top tier maps to Astra. These are workflow roles, not claims of identical capability.
- A subagent starts with a clean context: give it the goal, paths, acceptance criteria and result format. Independent parts run in parallel; dependent ones in order.
- A delegate ends its report with one status: DONE, DONE_WITH_CONCERNS, NEEDS_CONTEXT or BLOCKED. BLOCKED or NEEDS_CONTEXT is the evidence that triggers escalation or a better brief; the parent never retries it unchanged.
- Queue escalation (called bridge in some projects): a standard run that reports blocked with escalate=true is retried once on high; a second failure goes to the owner.
- Queue bridge notification: start a queue bridge (Codex or any detached runner) as a plain command with `run_in_background` and NO `&` or subshell. The completion notice fires only when that background task itself exits; a detached bridge ends the task at once and nobody learns when the work finishes (owner complaint, the Unity game project, 2026-12-07). Then read the task's result file, not the whole log.
- Deterministic scripts and the current agent come before delegation for tiny or mechanical work.
- Effort per task type: `defaults/ROUTING.json` `effort_by_task_type`.

<!-- rule: routing.verification-by-risk
title: 🧪 Verification by risk
description: A script, not the model, scores the change and sets how deeply to check it.
section: agents.routing
covers: ["A script scores the change", "Light, standard or full checks", "The level is never lowered"]
-->
## 🧪 Verification by risk
- `modules/tools/scripts/risk_score.py` scores the diff (never the model): sensitive paths, size, code without test changes, cheap tier or retry, learned rules. Default rules: `defaults/RISK-RULES.json`; a project overrides with `.ai/RISK-RULES.json`.
- LIGHT 0-2: fast gate of the changed area. STANDARD 3-5: plus the full project quality gate. FULL 6+: plus an independent `reviewer` on diff and spec and a manual-check request.
- A level may be raised by hand, never lowered below the script. Status: report-only until the owner switches it on in the project's stop gate.

<!-- rule: routing.feedback-loop
title: 🔁 Feedback loop
description: Add one line per finished task to logs/routing_log.jsonl: type, model level, success.
section: agents.routing
covers: ["Log every finished task", "Weekly statistics with suggestions"]
-->
## 🔁 Feedback loop
- Every finished task appends one line to the project's `logs/routing_log.jsonl`: `modules/tools/scripts/routing_log.py --type <type> --tier <tier> --first-pass yes|no --fixes N --commit HEAD`. A fix of an earlier task's bug adds `--regression-of <ref>`.
- Weekly (or inside `usage-optimize`): `modules/tools/scripts/routing_stats.py --out logs/routing_stats_<date>.md`. It only proposes (tier up or down per task type, lower effort, risk points per area, high-tier share), with at least 10 tasks per group. Proposals go to the owner in one form; approved ones change `ROUTING.json` or `RISK-RULES.json` after a backup. Design: `docs/ROUTER-LOOP.md`.

<!-- rule: routing.top-tier-needs-owner
title: 🔝 Top tier approval
description: The agent explains why and waits. It never switches up on its own.
section: agents.routing
covers: ["Never chosen automatically", "Explain why and wait for your yes"]
-->
## 🔝 Top tier needs owner approval
Never automatic, not in unattended runs (AUTO), not in the task queue or bridge, and not because a task is critical. Explain why the high tier is not enough (attempts, evidence, exact scope, expected cost and gain), ask, and wait for an explicit yes. Approval covers analysis only, not implementation, extra agents or xhigh effort.

<!-- rule: routing.load-balancing-with-a
title: ⚖️ Second agent
description: Applies only when a second agent is switched on. By default one agent does everything.
section: agents.routing
covers: ["Only when a second agent is on", "What goes to Codex", "What stays with the main agent", "Move work when one vendor is slow", "Client data only if allowed"]
-->
## ⚖️ Load balancing with a second agent (optional; owner decision 2026-11-19, made opt-in 2026-11-23)
Applies only when a second agent is enabled in config (today `codex.enabled`; `sox config show`). Default is `solo`: one main agent, nothing here applies and nothing breaks. With a second agent, the main agent (the one running the session) is the lead for code and anything mathematical and the second agent is its subcontractor, so load and limits are shared. The main agent writes the brief, gives the orders, integrates and verifies. The subcontractor follows the brief and the parent's instructions, reports with a status (DONE, DONE_WITH_CONCERNS, NEEDS_CONTEXT, BLOCKED) and never commits, pushes or finalizes.
- Standing rule (second agent enabled): the main agent splits every task before starting, and sends every part from the delegable list below to the second agent. Tests (running suites, gates, long builds), reviews and other expensive work that needs no decision go to the second agent by default; the main agent keeps decisions, code and maths. No small-things exception (owner decision 2026-11-20).
- Second agent by default (Codex via `/codex:rescue` from Claude Code; when Codex is the main agent these just stay there):
  - searching files and the repo, collecting facts across many files
  - research on the internet (sources, docs, how others solve it)
  - 2D and 3D art that is judged by look, not by maths: concept art, textures, sprites, models and renders made by hand or by a generator (image generation itself only under `defaults/rules/CODEX-ART.md`: it costs 3 to 5 times a normal turn, so by default Codex gets the scripts and gates, not the generation)
  - summaries of long logs and test output, first drafts of docs and translations
  - mechanical edits from a clear pattern (rename, move, boilerplate)
  - running test suites and gates and reporting only failures; independent review of every logic diff (`/codex:review` or `socratex_reviewer`) before commit
  - expensive, non-decision work: long log analysis, broad sweeps, bulk edits
  - rescue after two failed attempts on one tier, or a second diagnosis of a hard bug
- Main agent by default: writing and changing code, algorithms, geometry and other maths (physics, collision, generation formulas), 2D and 3D graphics built on maths (procedural and generated shapes, meshes, noise, shaders, geometry), architecture and plans, integration, finalizer, commits.
- Balance by load: when one vendor is near its limit or slow, move the delegable part to the other. Never move code or maths to the second agent just to save limits.
- Image generation (owner decision 2026-11-30): the main agent may only suggest graphics methods. The second agent (Codex) can generate and edit images itself, so it decides whether to use its image generator or draw procedurally; the main agent cannot generate images, only algorithmic ones. Briefs for art work state the goal and may suggest a method, never order one, and say when the source art was itself AI-generated (then editing it with a generator fits).
- A second agent's result is a lead, not proof: the main agent checks it with the gate. Art is judged by the owner.
- Client or sensitive data goes to the second vendor only if the project allows it.

<!-- rule: routing.subcontractor-specifics
title: 🧩 Subcontractor limits
description: The main agent integrates and finishes. The second one never commits or pushes.
section: agents.routing
covers: ["The main agent commits and integrates", "Tests and approvals are never relaxed"]
-->
## 🧩 Subcontractor specifics (second agent)
- Parent owns integration, task-ledger updates and finalization. Delegates never commit, push, finalize, start unattended loops or mark tasks complete.
- Tests, gates, architecture approvals and owner acceptance are never relaxed by routing.

<!-- rule: routing.progress-rows
title: 📊 Progress rows
description: Applies only with the optional progress pack, which is off by default.
section: agents.routing
covers: ["Progress bar comes as an optional pack"]
-->
## 📊 Progress rows
- Optional pack `progress` (disabled by default; `sox pack show progress`). Not part of the core flow.
