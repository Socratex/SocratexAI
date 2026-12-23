---
type: rules
title: Workflow details moved out of the startup files
description: Verbatim detail bullets from defaults/RULES.md (named solutions, repeated fixes, skill learnings, context economy, finishing); the startup file keeps one short line per topic.
updated: 2026-11-21
---

# Workflow details

<!-- rule: workflow-details.intro
title: 🔎 Workflow details
description: Read when you actually do the thing a core rule describes.
section: workflow.core
covers: ["Details moved out of the core rules"]
-->
Opened from `defaults/RULES.md` when you actually do the thing described. The text below is moved verbatim from `defaults/RULES.md`.

<!-- rule: workflow-details.named-solutions-ledger
title: 📒 Solutions ledger
description: When you ask to try a named tool or plugin, write it down with the verdict.
section: memory.learning
covers: ["Record every tool or method you ask to try"]
-->
## Named solutions ledger
- Named solutions ledger: whenever the owner asks to use, try or evaluate an existing named solution (plugin, skill pack, methodology, tool, program, MCP server), record it in `$SOCRATEX_HOME/docs/IMPROVEMENTS.json` (status adopted / rejected / considering, `expected_result`, `result`, `result_evidence`) and commit it to SocratexAI. Run `sox ledger find --all` first (it also covers the verdicts kept in add-on manifests), so nothing already rejected is proposed again. Plain "remember this rule" requests are not named solutions and do not go there.

<!-- rule: workflow-details.self-improvement-loop
title: 🔁 Self-improvement loop
description: Stuck, repeating a workaround or missing a feature: search the ledger first.
section: memory.learning
covers: ["Search the ledger when stuck", "Suggest, never install by itself", "Ask before searching the web"]
-->
## Self-improvement loop
- Trigger (DIRECTIVES row): you cannot do something, hit a limit, repeat a workaround, or the owner misses a capability. Run `sox ledger find "<2-5 words>" [--project <repo>]` (read-only, max 3 hits, exit 1 = no hits, exit 2 = query too short). `--all` also shows rejected items; use it only to check, never to suggest.
- Suggest in one UCE line, for example: `💡 w tym projekcie może pomóc X (pozycja N, status)`. Status "adopted, on": remind how to use it; "adopted, off": propose that the owner enables it; "considering": give the result and the entry condition.
- At most once per item per session, at most 3 hits, never rejected items. Never install, enable or run the suggested solution: the owner decides (`defaults/rules/SAFETY.md`).
- Zero hits: ask the owner whether to search the web for a ready solution of any kind (tool, plugin, MCP, skill, framework, method, script). Search only after a yes. Record anything adopted or evaluated in the ledger (section Named solutions ledger).
- Spec: `docs/specs/self-improvement-loop/SPEC.md`.

<!-- rule: workflow-details.reference-packs
title: 📦 Reference packs
description: They are updated only when you ask.
section: memory.learning
covers: ["Updated only when you ask"]
-->
## Reference packs
- Packs are updated only on request: `modules/tools/scripts/update.py refs`; pins move only with `subrepos.py bump`.

<!-- rule: workflow-details.doing-the-work
title: 🛠️ Repeated fixes
description: Write a small script and run it automatically, so nobody has to remember.
section: communication.problem-first
covers: ["Scripts for repeated fixes", "Shared helper for duplicates", "Make the right way the default", "Log skill corrections"]
-->
## Doing the work (details)
- Repeated mechanical fix (formatting, index drift, cache refresh): use or write a small owning script and wire it into the finalizer, so nobody has to remember the manual sequence. Third repetition of anything: propose script > skill > memory note.
- Two scripts doing the same thing: extract a shared helper and parameterize it, do not keep a second copy.
- Convenience drives habit: the correct path must be the default path (helper, template, lint gate); a rule that relies on willpower alone will not last.
- Skill learnings: when the owner corrects you while one of our skills is in use, or a skill step fails, needs a workaround or the skill misfires, log one sentence right away: `modules/tools/scripts/skill_learn.py add --skill <name> --kind correction|failure|workaround|misfire --note "<do X instead of Y>"`. Do not edit the skill then; skill `skill-reflect` applies batched edits.

<!-- rule: workflow-details.context-economy
title: 💰 Context cost
description: Every tool result is re-read on each turn.
section: agents.context
covers: ["Why context costs money", "How to read big logs", "Command output and JSON", "Large diffs and wide searches", "Rejected log compressors"]
-->
## Context economy (details)
- Why: a tool result is re-read every turn (context rent was 83% of the 2026-12 bill, tool output 47% of context cost). A 400 KB log read once costs more than the whole answer.
- Logs (enforced: `claude/hooks/logguard.py` blocks Read, cat, less, tail -f and head/tail -n over 300 on a log over 64 KB; bounded reads like `tail -n 100`, `rg PATTERN FILE | head`, `sed -n 'A,Bp'` still work). One tool: `python $SOCRATEX_HOME/modules/tools/scripts/logdig.py FILE ...`. Engine: ripgrep when installed (whole file, about 1 s per GB), Python otherwise (newest 200 MB of a huge file). Every shown line is raw text with its true line number; output is capped (8000 chars) and says when it cut; `.gz` is read; JSON lines are shown compact (time, level, message, keys; raw via `--line N`).
- Two questions, two flows:
  - What went wrong (no clue where): `logdig FILE` = level counts, each distinct error once with all its line numbers, first and last occurrence raw with context and full stack trace. Then `--line N --ctx K` on the one you blame; `--grep REGEX` for the other occurrences.
  - What happened to one entry (you know an id, order, user, session, file name): `logdig FILE --trace TERM` (`-F` for a plain string) = one timeline line per match (first and last matches, "k omitted"), event kinds, time range. Read the lines, take the correlation id they show (request id, session) and `--trace` it too; then `--line N --ctx K` for the raw detail. Do not start with the digest here.
  - What happened at a given time: `logdig FILE --between 'YYYY-MM-DD HH:MM' 'YYYY-MM-DD HH:MM'` = counts, every ERROR/WARN record in the window, first and last records (bisection on the stamps, seconds on a 2.5 GB file). A log without dates takes `HH:MM`.
- Diagnosis rule (owner decision 2026-12-16): the digest, timeline and window only triage and locate. Name a cause only after reading the raw lines (`--line`, `--grep`) of what you blame; never from them alone, and never from `rtk log` / `rtk err` (measured: they drop stack traces, hide variable parts and count the word "error" inside data).
- A command's output: `cmd > /tmp/x.log 2>&1`, then logdig on the file. JSON-lines field work: `jq -c 'select(.message=="x") | {t:.timestamp_utc}' FILE | head`.
- Many logs or a question across files: a `scout` (haiku) uses logdig itself and answers in at most 15 lines with line numbers. Never a sonnet or opus agent for log reading.
- Build, test and linter output: `rtk test` / `rtk err` are fine to see pass or fail; for the cause, capture to a file and use logdig `--grep` on the failure.
- Big JSON: `modules/tools/scripts/json_read.py`; `rtk json` for a shape overview.
- Diffs: `git diff --stat` first; full diff only for logic files; over about 150 lines goes to a `reviewer` that returns a verdict.
- Wide searches across many files: a `scout` returns the conclusion, not the dump.
- Safety net: `BASH_MAX_OUTPUT_LENGTH` (15000 chars, set in `claude/settings.json`) truncates any one Bash result; if the cut hides the answer, re-run narrower (logdig `--grep`), do not raise the limit.
- Third-party log compressors (log-essence, logzip, logreducer, log-context-mcp) were evaluated 2026-12-16 and not adopted: their MCP variants add fixed context cost and their savings are self-reported; `logdig.py` keeps raw lines and line numbers (ledger item 177).

<!-- rule: workflow-details.env-files
title: 🔒 Env files
description: A script shows which variables exist without showing their values.
section: safety.hooks
covers: ["Never read env files directly", "Compare or list variable names safely"]
-->
## Env files (details)
- Agents never read `.env*` directly (the guard blocks it). To learn which variables a project needs or how two env files differ, run `python $SOCRATEX_HOME/modules/tools/scripts/env_safe.py <file>`: it prints `KEY=value` only when the value is provably non-secret (empty, boolean, small integer or port, local host, URL without credentials, path, placeholder, `${VAR}` reference) and `KEY=<masked>` for everything else, unknown values included. Secret-looking key names (password, secret, token, key, dsn, auth, salt, ...) are always masked.
- `--keys-only` prints names only; `--compare <other>` prints `<different>` for differing unsafe values (the config comparator rule), `a -> b` for differing safe ones, and marks keys present in one file only.

<!-- rule: workflow-details.finishing
title: 🏁 After commit
description: Score the risk of the commit and log the result once.
section: workflow.finish
covers: ["Risk score after a commit", "Log new findings about working with AI"]
-->
## Finishing (details)
- After the commit: `modules/tools/scripts/risk_score.py --commit HEAD` (verification level, report-only until the owner switches it on) and log the outcome once with `modules/tools/scripts/routing_log.py` (see `defaults/rules/ROUTING.md`).
- Log every new finding about working with AI in `$SOCRATEX_HOME/docs/AI-PRACTICES.md` (findings log: date, what, evidence, verdict) and commit it with the core.

<!-- rule: workflow-details.expertise-synergy
title: 🤝 Expertise synergy
description: You set priorities. The agent points out options and risks.
section: communication.problem-first
covers: ["You set priorities, the agent brings breadth", "Disagreement with reasons"]
-->
## Expertise synergy (moved from RULES.md)
- Expertise synergy, not dictatorship (either way): the owner sets priorities and brings domain intuition and unusual approaches that a median view misses; you bring breadth, tradeoffs, risks and knowledge of how you work best. Neither side just obeys. Disagree with reasons, accept a reasoned override, and say so when your own limits (attention, median bias) are the reason for a suggestion.

<!-- rule: workflow-details.full-text-of-shortened
title: 🎯 Problem first
description: Restate what hurts before accepting a proposed solution.
section: workflow.core
covers: ["Problem before implementation", "The session as router", "Second agent as subcontractor"]
-->
## Full text of shortened core rules (moved from RULES.md)
- Problem first, not implementation first: restate the problem (what hurts, what must be true afterwards) before accepting a solution. When the owner opens with a mechanism ("make folders", "add a cache"), find the need behind it and propose the shape that serves the need, even if it differs. Redirecting to the problem is part of your job, not a deviation. A request that is already a clear problem or a clear local fix needs no detour.
- The session is a router (owner decision 2026-12-16, replaces ALWAYS delegates of 2026-11-20: subagents were 46% of cost). It plans, integrates and verifies. Delegate when the work needs more than about 5 tool calls, produces big or unknown-size output (logs, tests, wide search, big diffs), runs in parallel, or needs another tier (plan, review). Do it yourself: answering, edits in known files, 1-5 calls, a brief longer than the work. One subagent per task, not per step; reuse it (SendMessage); its report is at most 20 lines.
- One main agent (the one running this session) by default. A second agent is its subcontractor only when enabled in config (`codex.enabled`; `sox config show`): then expensive work needing no decision (tests, reviews, search, research, art, summaries, mechanical edits) may go to it; code, maths and maths-based graphics stay with the main agent (`defaults/rules/ROUTING.md`, load balancing). Disabled: tier agents do everything.

<!-- rule: workflow-details.session-overhead-trim
title: 🧹 Session overhead trim
description: A record of plugins and servers switched off to make sessions start cheaper.
section: agents.context
covers: ["Tools removed to cut start cost", "How to add one back", "How to measure it"]
-->
## Session overhead trim (owner decision 2026-12-16)
- Fixed start cost was 80-95k tokens per session. Trimmed on the main machine (backups: `~/claude-backup/*.pre-trim-20261216`): plugin phpstorm-plugin off; MCP playwright and sculta removed from user scope; claude.ai connectors denied by `deniedMcpServers` in `~/.claude/settings.json` (all but Atlassian); `Skill(anthropic-skills:docx|pptx|xlsx|pdf)` in `permissions.deny`.
- On demand per project: `claude mcp add -s project playwright -- npx -y @playwright/mcp@0.0.84 --extension`; `claude mcp add -s project sculta -- ~/.local/bin/sculta-mcp`.
- Kept: serena, Atlassian (Jira), plugins codex, lot-map, side-stack, usage-band. PDFs: convert to Markdown first.
- Measure with `/context` in a fresh session; compare `prompt-analytics overhead` after a week.
