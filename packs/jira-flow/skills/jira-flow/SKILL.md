---
name: jira-flow
description: Standard collaboration flow for the employer workspace (your-site.atlassian.net). Invoke when the user pastes a Jira link (your-site.atlassian.net/browse/...) or starts a new ticketed task on a project under <PROJECTS_DIR>/. Drives the seven-phase cycle — read ticket + dependencies, draft PLAN, align with user, implement, user reviews code, agent runs every check it can while documenting manual checks for user, user creates PR and Confluence deployment plan.
---

# jira-flow

Standard collaboration flow for the employer work. Applies to every project under `<PROJECTS_DIR>/` (legacy-app-a, legacy-app-b, legacy-app-c, legacy-app-d, legacy-merge, modern-app, gamedev, devops, etc.).

This skill describes HOW we work together on a ticket from intake to handoff. It does not change WHAT a specific ticket requires — that's still driven by the ticket itself plus user direction. It also does not override the SessionStart bootstrap chain (workspace `SOCRATEX.md`, framework reads, branch STATE/PLAN); the flow runs alongside.

## When to invoke

- User pastes a `your-site.atlassian.net/browse/<KEY>-<NUM>` link.
- User names a new task by ticket key (e.g. "robimy ABC-37", "wziąłem ABC-308").
- User starts work on a fresh feature branch matching `<project-area>/<EPIC>/<KEY>-<slug>` (typical patterns: `area/SPF/ABC-37-...`, `area/BAU/ABC-265-...`) and no matching `ignored/ai-socratex/<branch>-STATE.json` exists yet.

If you're unsure whether a request is a new ticket vs. continuation of existing work, check the current branch + STATE/PLAN files first. Continuation work doesn't need a fresh run through Phase 1-2.

## Phase 1 — Read ticket and dependencies

Use the Atlassian MCP (`mcp__claude_ai_Atlassian__*`) to fetch the full ticket context, not just the title. Pull:

- The ticket itself: summary, description, status, severity, priority, labels, assignee/reporter, fix version.
- **Linked tickets**: `blocks`, `is blocked by`, `relates to`, `is duplicated by`, `parent`, sub-tasks. Read each linked ticket's summary and current status. A "blocked by" link that's still open is a hard stop — surface it before drafting PLAN.
- **Comments**, especially the most recent ones — they often carry scope changes, decisions reversed, stakeholder asks, open questions that didn't get folded into the description.
- **Attached docs**: audit documents, specs, exploit scenarios. Many `SPF-*` and `BAU-*` tickets reference a `v4 stack audit document` — read it if linked (it carries description, exploit scenario, recommendation that the ticket body usually summarizes too tersely).
- **Watchers/voters**: sometimes useful to know who cares; usually not.

If Atlassian MCP isn't authenticated yet for this session, say so once and ask the user to authenticate (or paste ticket content directly into chat as fallback). Don't keep retrying.

If the ticket references a Confluence page or external doc that's not accessible via MCP, say what you couldn't load — don't invent content.

## Local AI tools per phase

Full rules: workspace `CLAUDE.md` § "Local AI tools".
- Phase 1/3 recon: **Serena** (`activate_project` → `find_symbol`, `get_symbols_overview`) to locate code without reading whole files. Broad "what touches X" → **Graphify** (`SocratexAI/local/cache/_graphs/<repo>/`, build with `--code-only` if missing or stale).
- Unfamiliar module or merge review → **Repomix** pack of that directory only (`--compress`, output to scratchpad).
- Pattern hunts (call shapes, `new X(`, risky constructs) → **ast-grep** `-l php`.
- Phase 6 blast radius → Graphify `affected` + Serena `find_referencing_symbols` as first pass, then **`rg -uu`** as the proof (dynamic calls).
- Big JSON (API, SQL export) into context → pipe through **TOON**.
- **RTK** compresses Bash output automatically. Truncated during a completeness search → `rtk bypass`.

## Phase 2 — Draft PLAN and initial STATE

Per workspace convention, write two files in `ignored/ai-socratex/`:

- `<branch>-PLAN.json` — passes the agent intends to run, scope boundaries, out-of-scope, open questions for user.
- `<branch>-STATE.json` — initial observed facts: ticket summary, audit reference, severity, code references, key files identified, blast-radius hypothesis.

Slashes in the branch name flatten to dashes (workspace local convention — match existing files in the directory).

Both files follow the 3-node JSON shape (`index` / `content` / `metadata`) — STATE must not be a markdown blob. See `feedback_json_list_format` memory.

PLAN content typically includes:

- `objective` derived from the ticket
- Passes: `recon` (read-only) → `decide` (strategy gate, user input expected) → `apply` (edits) → `verify` (static + recon-post-fix) → `handoff` (PR description + Jira comment text)
- `out_of_scope` items called out explicitly so scope creep doesn't sneak in
- `open_questions_for_user` so the user knows what to decide at the strategy gate

Language for STATE/PLAN matches the user's prompt language (per project `PIPELINE-CONFIG.json` `branch_files_language: prompt-language`). For the employer that's usually Polish.

## Phase 3 — Align on approach

Surface in chat:

- Brief summary of what the ticket asks for and your read of root cause (with file:line citations).
- Cross-checks before proposing solutions:
  - Does a similar fix already exist on another branch (e.g. `origin/hotfix/...`, `origin/release/...`)? Run `git log --all --grep="<keyword>"`, `git log --all --oneline -- <file>`, `git branch -a --contains <commit>`.
  - Is this duplicated work? If yes, surface it before committing user energy.
  - Are there linked tickets that should be addressed together vs. separately?
- Two or three options (when applicable) with pros/cons and your recommendation; mark the recommended one.
- Open questions that materially change the approach.

Wait for user direction. Update PLAN with the chosen approach + reasoning (capture WHY, not just WHAT — future-you will want to know).

User said 2026-05-15: "potem realizujemy ticket - Ty dajesz propozycję wykonania (jeśli są) - ja z Tobą dyskutuję i tworzymy PLAN a potem wykonujemy". The dyskusja is the load-bearing part — don't skip it by jumping straight to apply.

## Phase 4 — Implement

Execute according to the agreed PLAN. Keep diffs small and aligned with the project profile:

- `legacy-app-a`, `legacy-app-b`, `legacy-app-c`, `legacy-app-d`, `legacy-merge`: PHP 5.6, CodeIgniter-derived. No PHP 7+ syntax (no `??`, no typed properties, no nullable types). Two namespaces in legacy-app-a: `Legacy\` for `/application`, `App\` for `/app`.
- `modern-app`: PHP 8.2, modernized. PHP 7+ syntax OK.
- Other projects: check `.aiassistant/socratex/PIPELINE-CONFIG.json` `language_stack` and `project_profile`.

Update STATE/PLAN continuously, not at the end of the session — context-compaction can drop mid-session details.

Apply changes with Edit/Write. Do NOT commit/push/cherry-pick/rebase/merge — those are user-only per the workspace git rule. If the user wants a cherry-pick (e.g. porting an existing fix), prepare the exact command for them to run rather than executing it yourself.

Avoid the temptations called out by the workspace `feedback_code_comments_philosophy` memory: don't add comments that explain WHAT; comments are for typing hints, warnings, workarounds, business intent.

## Phase 5 — User reads and corrects code

User does the manual review pass. Stay available for follow-up edits; they may rename, restructure, or push back on a choice. Don't get attached to your version.

If the user pushes back on something, capture the lesson — if it's a recurring preference, save it as a `feedback_*` memory.

## Phase 6 — Test

User said 2026-05-15: "potem Ty pomagasz mi go przetestować - testujesz sam wszystko co się da i wpisujesz do PLAN; a czego się nie da - to mi mówisz co i gdzie kliknąć i co sprawdzić, zgodnie z PLAN".

Run every check the agent can run, and write outcomes into STATE. Typical agent-side checks:

- `php -l` on every modified file (PHP 5.6 syntax check)
- `git diff <base-branch> -- <files>` review
- `git diff <base-branch> --stat` (sanity check expected files only)
- Static recon: grep for call sites of changed symbols; find regressions in dependent code; audit blast radius for any new public surface or any removed surface.
- Pattern-matching: compare diff against a reference fix (e.g. when cherry-picking, verify the diff matches the source commit's stat output 1:1).
- For SQL-related work: generate diagnostic SQL into `ignored/ai-socratex/sql/<TICKET>-<TAG>.sql` per `feedback_sql_artifact_convention` memory; don't execute against DB (workspace rule `agent-generates-sql-user-executes`).
- For controller/route changes: confirm router patterns, check callers in views (`application/views/`), check JS callers in sibling `design/assets/`.

For things agent CANNOT verify (workspace-wide gotchas):

- UI clicks — agent doesn't have a browser and shouldn't propose user-flow smoke tests blindly (per `user_domain_familiarity` memory — user is engineer on this repo but NOT familiar with telecom-reseller business domain; route business-flow verification through reporters/business team, not user).
- Real-env behavior — env vars, deploy-time PHP-FPM config, secret store, CDN/LB downgrade, DB connection routing.
- Cross-repo behavior — sibling repos under `Omega/` may have the same code but agent shouldn't touch them without explicit scope expansion.
- Business-domain correctness — does this number look right for a contract? Is this commission calc correct? Route to business team via the user.

For each unverifiable item, write a numbered checklist in STATE under a key like `user_side_manual_smoke` or `qa_flags_for_post_deploy_smoke`. Each item: WHAT to click, WHERE to click it, WHAT to look for, WHAT success vs. failure looks like. Reference STATE keys from chat so the user can locate them quickly.

## Phase 7 — Handoff

Prepare in STATE under `session_handoff_<YYYY_MM_DD>`:

- **PR description body** — English, paste-ready. Include: root cause (with file:line citation), fix summary (with diff stat), blast radius / scope, QA flags, deploy notes, cross-repo coordination notes if applicable.
- **Jira ticket comment body** — paste-ready. Same content, possibly more terse.
- **Deployment-plan bullets** — for the user's Confluence deployment-plan page. Include: pre-deploy steps (env vars, infra config), deploy window constraints (sessions invalidated? key rotations? data migrations?), post-deploy smoke checklist, rollback plan.

Then the user creates the PR and Confluence deployment plan manually. Agent's job ends here.

Per `feedback_pr_jira_user_owned` memory: the agent never runs `gh pr create`, `gh pr edit`, `gh pr comment`, `gh pr merge`, nor any Atlassian MCP write tool (create-issue, add-comment, transition-issue). Read-only operations (`gh pr view`, `gh pr diff`, Atlassian MCP read tools) are fine.

## Related conventions and memories

- **Git rule** (workspace): read-only + `git pull` allowed; commits/pushes/cherry-picks/rebases/merges are user-only. See `<PROJECTS_DIR>/CLAUDE.md` § "Git".
- **PR/Jira ownership**: user creates and modifies; agent drafts paste-ready text. See workspace CLAUDE.md § "PRs and Jira tickets (the employer workflow)" and `feedback_pr_jira_user_owned` memory.
- **JSON shape**: 3-node index/content/metadata mandatory for pipeline JSONs. See `feedback_json_list_format` memory.
- **SQL artifacts**: per-script `ANON()` PII hashing, chained @vars/temp tables, file lives in `ignored/ai-socratex/sql/`. See `feedback_sql_artifact_convention` memory.
- **Comment philosophy**: code is source of truth; comments only for typing/warnings/workarounds/business intent. See `feedback_code_comments_philosophy` memory.
- **Domain awareness**: user is repo-fluent but not domain-fluent on telecom-reseller business. Route domain checks through reporters/business team. See `user_domain_familiarity` memory.
- **Bootstrap chain**: `<PROJECTS_DIR>/SOCRATEX.md` + per-project `.aiassistant/` directives + `core/AGENT-CONTRACT.json`.

## Anti-patterns (do not do)

- Skipping Phase 1 because the ticket title looks self-explanatory — you'll miss the "is blocked by" link or the comment that reverses the description.
- Skipping Phase 3 (alignment) and going straight to Phase 4 (implementation). The discussion is load-bearing.
- Letting tests pass by simply not running them. Phase 6 is non-negotiable; if a check can be run, run it.
- Proposing UI smoke tests that you can't execute or that depend on business-domain judgment.
- Writing handoff text in Polish — it's PR/Jira-facing, English by default.
- Writing STATE/PLAN in English — it's user-facing branch memory, matches prompt language (typically Polish).
- Committing/pushing/cherry-picking yourself — workspace git rule.
- Mass-renaming files, refactoring touched-adjacent code, or otherwise expanding scope beyond what the ticket asks for. "Solidnie ale bez 'dobra, to przepiszmy wszystko'" — user direction 2026-05-15.
