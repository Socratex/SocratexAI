# 🧭 SocratexAI

🧭 One global AI core for **Claude Code** and **Codex**.  
Shared rules, reply style, a work flow kept as data, model routing with risk-based escalation, tier agents, skills (with a self-improving loop), hooks and tools.

🚀 Clone it once per machine.  
Every project then gets the same behavior by default.  
A project changes only what it names, in a standard override format.  
A `git pull` updates all of them.

🔗 Jump to: [What it is](#-what-it-is) · [Install](#-install) · [Make it yours](#-make-it-yours) · [Version history](#-version-history) · [License](#-license)

## 🎯 What it is

💡 SocratexAI is a set of house rules that your AI assistant (Claude Code or Codex) reads at the start of every session.  
Think of it as a work agreement: how to ask, how to split work, what never to touch, how to check before saying "done".

💡 A small rule core, not a framework.  
Sessions load compiled text: one global part and one project part.  
Their size has a norm in `core/budget.json`; a test fails above it and the configurator warns.  
Everything else loads only when a task needs it.

<details>
<summary><b>✅ What you get</b></summary>

🎯 The plain-benefit lines are our observation, not a measured result.

- ✅ One shared source of rules for Claude Code and Codex.  
  💰 Benefit: spend fewer limits.  
  The main session plans and checks.  
  Cheaper models do the searching and typing.  
  Big files are read in small pieces.
- ✅ A guard hook that blocks destructive git, secret-file reads and whole-file dumps of big ledgers.  
  Fail-closed, covered by tests.  
  Its rules are named data in `core/safety.json`.  
  The owner can relax a single rule from `local/` (details: Make it yours).  
  🔒 Benefit: a few dangerous commands (deleting history, reading password files) are stopped.
- ✅ The work flow as a table (`defaults/flow.json`): ordered if -> then steps that point at stages, roles, rule documents and gates.  
  A tiny `core/INIT.md` is what loads at session start.  
  Everything else loads when a step asks for it.  
  ✅ Benefit: fewer mistakes.  
  The assistant asks all open questions at once (with a suggested answer) instead of guessing.
- ✅ Adapters: `solo`, `duo` and `yolo` (config key `adapter`).  
  One extension registry (plugins, MCP servers, mods, skills, reference packs) you can switch on or off per project.
- ✅ Model routing with escalation on evidence.  
  A risk score for each diff.  
  An outcome log.  
  ✅ Benefit: a second model reviews the result in a separate context.
- ✅ Five shared skills, tier agents, and a loop that turns logged corrections into reviewed skill edits.  
  🧠 Benefit: a fix you gave once is logged.  
  It can become a permanent rule, after your approval.
- ✅ A compiler that builds the session text per project (`sox compile`) and an HTML configurator to choose rules and skill actions (`sox configure`).  
  💰 Benefit: a session loads only what you left switched on.
- ✅ An installer that asks first and backs up your config before touching it.  
  🔒 Benefit: your config is backed up before any change.

</details>

## ⚠️ What you do not get

- ⚠️ It does not make the AI smarter.  
  It changes how the AI is told to work.
- ⚠️ It does not replace your judgment on what is good for your project.
- ⚠️ Process rules are text the model follows.  
  The flow table is validated by code (`sox flow check`), but nothing forces the model to walk it.  
  Only the guard is enforced by a hook.  
  The guard is a safety net against mistakes, not a sandbox (not a wall).  
  It matches common command shapes and misses indirect writes (for example through `bash -c`).
- ⚠️ Not a full process kit.  
  The task flows are short tables, not long skills.  
  No enforced TDD, no long debugging method, no playbook library.
- ⚠️ No guaranteed savings.  
  We have no benchmark.  
  Some single parts were measured by us, the whole was not.  
  Young and small: one author, first commit 2026-04-28.  
  The routing loop and risk score are report-only and have little real data yet.
- ⚠️ Only Claude Code and Codex are supported (not Cursor, Gemini, OpenCode and others).
- ⚠️ Needs Python 3 for the installer and tools.  
  CI runs 3.12 on Linux and Windows (the minimum version is not verified).  
  Node is not needed, except for the optional flow-panel mod.
- ⚠️ Some defaults are the author's taste (emoji reply style, Polish profile example).  
  Language and name live in your own `local/profile.md`.

<details>
<summary><b>🔍 Is it for me</b></summary>

### ⚖️ Compare before you choose

💡 Want a deep, enforced-by-text engineering process (TDD, a full debugging method, many playbooks)?  
Or another agent than the ones supported here?  
Pick [superpowers](https://github.com/obra/superpowers) or [pstack](https://github.com/backnotprop/pstack) instead of SocratexAI.  
🔍 Checked by reading the pinned clones on 2026-11-18.  
File evidence is in `docs/AUDIT-pstack-ecc.md`.  
⚠️ Hooks were never run.

📦 **superpowers**
- ➕ Has, we do not: a test-first rule ("no production code without a failing test"), a four-phase debugging skill, a chain from idea to plan to subagent execution to review, plugins for many agent harnesses, a much larger test suite.  
  We copied only short versions of its fresh-evidence rule and its debugging stop.
- ✅ We have, it does not: a guard hook (it ships one startup hook only), a risk score and routing log (not found in the files read).
- 🤝 Similar: small startup text, model choice by role with escalation after failed fixes.

📦 **pstack**
- ➕ Has, we do not: 22 playbooks, a decision-log skill, recall and why skills, per-role model setup, plain skills with no dependencies.  
  Its review panels and multi-model setup: described in its README, not verified in files.
- ✅ We have, it does not: a guard hook (no hook config found), one JSON source for Claude and Codex tier agents (Codex support in pstack: not verified), a measured routing loop (not found).
- 🤝 Similar: short rules for proof before done and for explaining a measured number (we added short versions).

📦 **Others, one line each**
- 📚 ECC: far larger (hundreds of skills, many hooks, a Codex path).  
  Rules are loaded always, so install selectively.  
  Not run, hook quality not verified.
- 📚 spec-kit: spec-first workflow with templates.  
  A different job from a rule core.  
  Our `spec` skill is a one-form interview, much smaller.

⚠️ Not claimed anywhere above: that SocratexAI gives better results than any of these.  
There is no benchmark.

### 🧳 Use only part of it

💡 The pieces are plain files, so you can take only what you need.

- 📜 **Rules only:** the rule text in `defaults/RULES.md`, `defaults/STYLE.md` and `defaults/rules/` reads fine without Python.  
  ⚠️ But it points at things you would not have: `modules/tools/scripts/skill_learn.py`, `risk_score.py`, `routing_log.py` and `json_read.py`, the `$SOCRATEX_HOME` variable, `local/profile.md`, `defaults/DIRECTIVES.json` and `INDEX.json`.  
  Those references would dangle: edit them out or copy the tools too.  
  Python-free means "text only", not "everything works".
- 🧩 **Skills only:** `skills/<name>/SKILL.md` are standard skill folders.  
  We only tested them in Claude Code and Codex.  
  Other agents that read this format should work but are untested.
- 🛡️ **Guard only:** `claude/hooks/guard.py` is one stdlib-only Python file for the Claude Code `PreToolUse` hook.
- ⚠️ A separate "rules and skills only" installer mode does not exist yet.

### 📒 How careful the choices were

📒 The ledger `docs/IMPROVEMENTS.json` records every tool and method we weighed (format: see Docs).  
Counts at the time of writing (2026-12-24):

| Measure | Count |
|---|---|
| Weighed in total | 149 |
| Adopted | 69 |
| Rejected after evaluation | 34 |
| Still open or parked | 46 |
| With proof measured by us | 20 |

⚠️ Part of the adopted items are our own scripts, hooks and skills (about 25 by a rough read of the descriptions).  
The ledger does not track this, so treat it as an estimate.  
"Better than the alternatives" is our judgment, not a comparison result.

</details>

## 🚀 Install

```bash
git clone https://github.com/Socratex/SocratexAI.git ~/SocratexAI
python ~/SocratexAI/modules/tools/scripts/install.py
```

▶️ Nothing happens before you answer.  
The installer asks before changing anything and backs up your config first.  
You can answer "I don't understand" to get an explanation.

<details>
<summary><b>🙋 What it changes on your machine</b></summary>

🔒 The installer shows the reason for each question.  
Enter takes the recommended answer.  
Your answers are saved in `local/install.json` (gitignored).  
`--sync` and the post-pull hook reuse them and never ask or widen anything.

| Question | Recommended | Why it exists |
|---|---|---|
| Config folders | auto-detected (`CLAUDE_CONFIG_DIR`, `CODEX_HOME`, else `~/.claude`, `~/.codex`) | non-default layouts just work |
| Claude Code / Codex | whatever is detected | each side is optional |
| Merge into `settings.json` | yes | installs the guard hook and secret deny rules; without it the guard is **not** active |
| Codex plugin in Claude | only if Codex is present | adds `/codex:review` and `/codex:rescue` |
| Flow panel mod | no | optional local usage view |
| UCE reply style | yes (a personal style, say no for neutral replies) | very short, emoji-led replies; optional at install |
| Git hooks, `SOCRATEX_HOME` variable | yes | auto-sync after pull, leak scan before push |

```bash
python modules/tools/scripts/install.py --yes           # no questions, recommended answers (for scripts)
python modules/tools/scripts/install.py --reconfigure   # ask again
```

✅ The installer is idempotent.  
It backs up your current agent config first (`~/claude-backup/`).  
Then it does this (for the parts you accepted):

| Target | What it gets |
|---|---|
| `~/.claude/CLAUDE.md` | managed, generated stub: a few safety lines and one import of `compiled/_GLOBAL/CLAUDE.md` (core rules, reply style, profile, extensions); your own text outside the block stays |
| `~/.claude/settings.json` | deep merge of `claude/settings.json`: guard hook (blocks destructive git, secrets, big-ledger dumps), deny rules for secrets, `SOCRATEX_HOME` env |
| `~/.claude/agents`, `~/.claude/skills/<name>` | `agents` links to the generated `targets/claude/agents` (built from the sources in `claude/agents/`); skills link to `skills/`, `claude/skills/` |
| `~/.claude/INDEX.json` | entry pointing at this repo's `INDEX.json` (other indexes kept) |
| `~/.codex/AGENTS.md` | generated from the same core rules + `codex/AGENTS.md` + `local/profile.md` |
| `~/.codex/agents/socratex_*.toml` | agent profiles generated from `defaults/ROUTING.json` |
| `~/.codex/skills/<name>` | links to the shared `skills/` |
| `SOCRATEX_HOME` | user environment variable and Codex shell environment |
| `.git/hooks` | `post-merge` reruns `install.py --sync` after every pull; `pre-push` runs the leak check |

⚠️ Trust: because of the `post-merge` hook, code from this repo runs on your machine on every update.  
`settings.json` gets the guard hook.  
Read the diff before you pull, or skip the git hooks at install.

🔧 Two install tools, two jobs.  
`install.py` is the interactive installer (`--check`: what is missing or stale in your agent config).  
`sox install` generates `targets/` and plans or applies them (`--check`: `targets/` missing, stale or hand-edited).

```bash
python core/sox install --plan                    # generate targets/ and diff against your agent config, changes nothing
python core/sox install --yes                     # apply after an automatic backup (refuses without --yes)
python core/sox install --check                   # exit 1 when targets/ is missing, stale or hand-edited
python modules/tools/scripts/install.py --check   # what is missing or stale in the installed agent config, changes nothing
python modules/tools/scripts/install.py --sync    # regenerate (the post-merge hook does this)
python modules/tools/scripts/backup.py --list     # config backups; --restore <zip> to roll back
```

</details>

<details>
<summary><b>🔌 Optional third-party add-ons</b></summary>

💡 [CC-Usage-Band](https://github.com/JetsonChan/CC-Usage-Band) (MIT): one line above the prompt with the 5-hour and 7-day limits, context window and cache hit rate.  
Draws it as SVG in the desktop Code tab.  
It overlaps with the flow panel only a little: the band shows limits, the panel shows where tokens go.  
Install it yourself: `claude plugin marketplace add JetsonChan/CC-Usage-Band`, then `claude plugin install usage-band@cc-usage-band`.  
We read its code before installing (no network, no process execution, no file writes), but only for the version we tried (1.0.6).  
⚠️ Read it again before you install.

💡 [lot-map](https://github.com/alexeyw/lot-map) (MIT): a live map of tool calls, agents, skills and hooks in a pane beside the chat, with a context ring.  
It makes no model calls and no network requests (per its privacy page and our grep of its hooks, version 0.14.1).  
In the desktop app it shares one plugin pane with the flow panel as a second tab.  
Install it yourself: `claude plugin marketplace add alexeyw/lot-map`, then `claude plugin install lot-map@lot-map`, then `/lot-map` in a session.  
⚠️ It follows its main branch, so read the diff before updating.

</details>

<details>
<summary><b>🧠 How it works</b></summary>

1. 🚀 **Start:** the agent loads the compiled global part and the compiled project part (`CLAUDE.local.md`).  
   A SessionStart hook recompiles when the sources changed.  
   Longer rules stay on disk and are read only when their condition holds.
2. 🧭 **Flow:** `sox flow show` prints the table in `defaults/flow.json`.  
   The agent sets a few facts (task size and type, areas touched, unclear requirements, risk).  
   It walks the steps whose condition holds: spec for big or unclear work, plan, delegate to a tier role, implement, deterministic gate, risk-based review, commit, log.
3. 🪆 **Roles and routing:** `scout` (cheap), `implementer` (standard), `planner` and `reviewer` (high).  
   A failed gate or a blocked report moves work one tier up.  
   `risk_score.py` sets how deep verification goes.  
   The default is `solo`: one main agent, Codex off.  
   A second agent (Codex) works as subcontractor only when you enable it in config (`adapter: duo` or `codex.enabled`).
4. ⚙️ **Config:** layered, last wins (order: Make it yours).  
   Defaults work out of the box.  
   A project overrides single values in `.socratex/config.json`, checker registries in `.ai/review.json` and `.ai/planning.json`, flow steps in `.socratex/flow.json` and guard patterns in `.ai/guard.json`.  
   Format and examples: [docs/OVERRIDES.en.md](docs/OVERRIDES.en.md).
5. 🏗️ **Generated files:** `sox install` builds `targets/` from the sources and applies it to your agent config after a backup.  
   Hand edits of generated files are detected.

</details>

## 🛠️ Make it yours

<details>
<summary><b>🛠️ Change or extend it without touching the repo</b></summary>

💡 Your own changes live in `local/` (outside git).  
A `git pull` never overwrites them.  
Never edit `core/`, `defaults/` or `modules/` (they change with every update).

🔢 Config layers, last wins:  
`defaults/` and `modules/` -> adapter -> `local/overrides/` -> base group(s) -> `local/groups/<group>/` -> the project's `.socratex/config.json` -> `local/projects/<key>/config.json`  
`sox config show` prints every value with the file it came from (for both group layers the source is `group`).  
📌 Project rules win over the core, except safety rules, which projects can only make stricter.

🔒 Safety rules are relaxed only from your own `local/` layers.  
A project file or config inside the repo cannot relax them.  
`sox config show` lists every relaxed rule.

✍️ Three common cases:
- 👤 **Your own profile** (language, name, taste).  
  Edit `local/profile.md`.
- 🧩 **Your own extension** (plugin, MCP server, skill, mod).  
  Add a manifest in `local/extensions/<name>.json` (it wins over the repo one).  
  Switch it on with `sox ext enable <name>`.
- 📐 **A rule or setting for one project.**  
  Put it in that project's `.socratex/config.json` (the team sees it).  
  Or in `local/projects/<key>/config.json` (private).

📖 Full format (files, keys, merge rules, examples): [docs/OVERRIDES.en.md](docs/OVERRIDES.en.md).

🔐 Privacy: everything that names you, your machine or private projects belongs in `local/`.  
The pre-push hook runs `modules/tools/scripts/check_leaks.py`.  
It blocks user-profile paths, tokens and every pattern in `local/sensitive-patterns.txt` (the leak check).

</details>

## 🗂️ Projects

<details>
<summary><b>🚪 Onboarding and the project knowledge hub</b></summary>

🔍 `sox project check` audits a project against the current setup (rules: `defaults/project-check.json`).  
It looks for leftovers of the v1 pipeline, missing or invalid `.socratex/config.json`, long or duplicated entry files, forked core scripts, non-standard overrides.  
It only reads.  
🛠️ `sox project init` creates the files a project is missing from `templates/project/` and the knowledge skeleton from `templates/knowledge/`.  
It never overwrites.

🗂️ Everything an agent should know about a project lives in one place per computer: `local/` (outside git), or in the repo with storage mode `repo`.  
`sox context` prints the files to read in one fixed order, so nobody has to guess what was missed.

```
local/projects/<key>/   project.json, PROJECT.md, DOMAIN.md, DEVIATIONS.md, rules/*.md, config.json, flow.json
local/groups/<group>/   group.json, GROUP.md, rules/*.md, config.json   (projects that share rules, set by `group` in project.json)
local/tickets/<PREFIX>/<TICKET>/   ticket working memory (a prefix with no project is reported by `sox project check`)
```

- 🔑 Key: the repo folder name, unless a `project.json` binds a different repo folder with its `path` (the `name` field is the key).  
  Two repos with the same folder name: `sox project init <path> --name <other-key>`.
- 📄 `project.json` (`schema_version` 1): `name`, `summary`, `group`, `path`, `ticket_prefixes`, `rules`, `storage: {"mode": "repo" | "local"}`.  
  Unknown keys are errors naming file and key.
- 💾 Storage mode (`storage.mode`): `repo` keeps the data in `<repo>/.socratex-ai/` (committed with the project).  
  `local` keeps it in `local/projects/<key>/` (the repo stays untouched).  
  `project.json` always stays in `local/projects/<key>/` with the path.  
  One resolver finds the folder for every reader.  
  A project without `storage` behaves as `local`.  
  A folder that contradicts the mode is an error.
- 🕰️ Legacy `knowledge: {"mode": "local" | "repo" | "external", "path": "..."}` is still read for old projects that have no `storage`.  
  Setting both is an error.  
  `sox project migrate` supports only local data from that layout.
- 🧬 Group inheritance: `group.json` may list `extends: ["other-group"]`.  
  Bases apply first (config and `sox context` rows), then the group itself, so the project's own group wins.  
  A cycle or an unknown base is an error naming the file and the key.
- 🎚️ Conditional rule files: `group.json` and `project.json` may declare `rules: [{"file": "x.md", "load_when": "..."}]` (file relative to that folder's `rules/`).  
  `sox context` lists those files with the condition (`[load when: ...]`) instead of as unconditional reads.  
  Undeclared rule files stay unconditional.
- 🗃️ Generated, big data (code graphs, tools, indexes) lives in `local/cache/`.  
  `sox backup` saves `local/projects`, `groups`, `tickets`, `handovers`, `notes` and `archive`, never `cache`.
- 📝 `DEVIATIONS.md`: where the project differs from the SocratexAI standards and why.  
  `sox project list` shows which config keys it overrides.
- 📌 Extra folders to skip: config key `project_check.exclude` (globs) and `read_only_dirs` in `.ai/guard.json`.  
  Project model tiers: only the config key `routing.tier_overrides` (`.ai/ROUTING.json` is deprecated).
- 💡 On a clean clone there is no `local/`.  
  `sox context` lists only the defaults and `sox project init` creates the folders.  
  Preference files in `sox context` are relative to the SocratexAI root.  
  `project:<path>` means relative to the project repo.

```bash
core/sox context [--project <repo folder>] [--json]   # ordered read list: layer, file, why, exists; general to most important
core/sox project check [path] [--json] [--strict]     # without path: the whole hub (collisions, orphan prefixes, broken files); with path: repo audit plus its knowledge; exit 1 on errors (--strict: warnings too), 2 on wrong usage
core/sox project init <path> --storage repo|local [--write] [--name K] [--group G] [--prefix P] [--summary S]   # --storage is required (unless --no-knowledge); dry run by default; --write creates only the missing files
core/sox project explain <RULE-ID>                    # what the rule means and how to fix it
core/sox project list [--json]                        # project, group, storage mode, overridden keys, summary
core/sox project show <repo folder or key>            # summary, group, overrides and DEVIATIONS.md
core/sox project adopt <old folder> --project <key> [--include G] [--exclude G] [--yes]   # copy old knowledge files in; plan only without --yes, never overwrites or deletes
core/sox project adopt --repo <repo folder> [--write]  # fresh clone: recreate the local pointer for a repo that has the storage folder
core/sox project migrate <project> --to repo|local [--write]   # move the project data between the two storage modes (dry run by default; copy, verify, switch, then delete)
```

</details>

## 🧩 Extensions

<details>
<summary><b>🧩 Extension registry and reference packs</b></summary>

🧩 One registry for plugins, MCP servers, mods, skills and reference packs.  
A manifest per item in `modules/extensions/<name>.json` (yours in `local/extensions/<name>.json`, which wins).  
Kinds: `ref` (read-only reference, never run), `install` (changes the agent config), `note` (recommendation only).  
Enabling is plain config: the key `extensions` lists the enabled names.  
Entries with `default: true` in `defaults/configurator.json` seed it, and each layer can `$append` or `$remove`.  
The enabled ones cost one line each at session start.

```bash
core/sox ext list [--project P] [--category C] [--status S]   # grouped by category, shows on/off for the project
core/sox ext show <name>
core/sox ext add <url>                  # trial manifest in local/extensions + an entry in docs/IMPROVEMENTS.json
core/sox ext enable|disable <name> [--project P]
core/sox ext install <name> [--yes]     # dry run; --yes backs up the agent config first, then runs the commands
```

### 📚 Reference packs

📦 The extension manifests of kind `ref` (`modules/extensions/*.json`) list 15 read-only agent toolkits (superpowers, pstack, ECC, anthropics/skills, spec-kit, BMAD, awesome lists, ...).  
Each has a category and a pinned commit.  
They are **not in this repo**.  
The install asks whether to download them.  
They land in `~/ai-refs` (or the folder you choose).  
They are never installed, linked or run.  
When SocratexAI lacks a capability, the agent searches them and only suggests a match.  
Their text is treated as third-party data.  
The guard blocks edits inside that folder.  
They sit outside the repo so that a nested `CLAUDE.md` or `AGENTS.md` inside them is not read as project rules.  
⚠️ That is the intent; it is untested.

```bash
python modules/tools/scripts/update.py self    # git pull --ff-only in SocratexAI
python modules/tools/scripts/update.py refs    # download/checkout the pinned commits (one try per pack, errors listed, exit 1 on any)
python modules/tools/scripts/subrepos.py bump <name>        # show upstream changes since the pin, move the pin only after your yes
python modules/tools/scripts/subrepos.py search --cat gamedev game design   # filler words ignored; name/description outrank body text
```

📌 Pins live in the tracked manifests (`source.commit`), so another machine gets the same versions.  
`--sync` and the post-pull hook never touch the packs.

</details>

## 📖 Reference

<details>
<summary><b>🧱 Structure</b></summary>

```
SocratexAI/
  core/          in the repo, not overridden by users: the code and the few files that decide
    INIT.md        the only startup file; routes to the flow
    safety.json    named safety rules the guard enforces; relaxable only by the owner
    core.py        resolver: merges the layers, validates them, writes state/effective.json
    sox            the one command line (config, flow, ext, install, index, ...)
  defaults/      what works without any setup (data and documents, overridable per layer)
    config.json    base config
    flow.json      ordered if -> then work steps (stages, roles, rules, gates)
    adapters/      solo (default), duo, yolo (bundles of config values, chosen by the config key `adapter`)
    preferences/   code, commits and communication standards (pointers to the rule documents)
  modules/       self-contained capabilities, each with module.json and tests next to the code
    stages/        review and planning (checker registries, selectors, reports)
    engine/        shared engine of both stages (chunking, merge, findings schema)
    routing/       tiers, roles and escalation (risk score, routing log; tier agents live in claude/agents)
    memory/        skill learnings and the improvements ledger
    tools/scripts/ install, backup, update, check_leaks, build_index, state, subrepos, ...
    extensions/    one manifest per plugin, MCP server, mod, skill or reference pack
      gpt/         ChatGPT share and archive tools (a module nested in the registry)
  targets/       generated agent files (`sox install`); gitignored, never edit by hand
  claude/, codex/  adapters: Claude Code agents, hook, mods, settings; Codex entry file
  skills/        shared skills (spec, memory-review, skill-reflect, ...)
  templates/project/  starting files for a project repo (AGENTS.md, CLAUDE.md, INDEX.json)
  templates/knowledge/ starting knowledge files per project (PROJECT.md, DOMAIN.md, DEVIATIONS.md, rules/)
  tests/         tests of the core, resolver and sox
  docs/          FLOW.md (generated), OVERRIDES.md, specs/, ledgers
  tools/         thin redirects to the old script paths for projects that still call them (`sox shims`)
  state/         logs, effective config, ledgers: machine output with rotation (gitignored)
  local/         your private layer (gitignored); `local.example/` seeds it
    overrides/     global overrides of defaults, stages, adapters and extensions
    projects/<key>/  private per-project knowledge, overrides and settings that do not live in the project repo
    groups/<group>/  shared knowledge and overrides of a group of projects
    tickets/         ticket working memory (see Projects)
```

📍 Three kinds of place:
- 📦 **In the repo** (`core/`, `defaults/`, `modules/`, adapters): changed by pull requests.
- ⚙️ **Generated** (`targets/`, `docs/FLOW.md`, `INDEX.json`): rebuilt from sources.
- 🔒 **Yours** (`local/`, `state/`): never committed.

</details>

<details>
<summary><b>🧰 Tools</b></summary>

🧰 The `sox` command line (`python core/sox <command>`):

| Command | Purpose |
|---|---|
| `sox config show [--project P]` | effective config with the source of every value, relaxed safety rules, enabled extensions, stage registry changes |
| `sox flow show \| check \| doc` | print the flow table (`--match fact=value`), validate it, regenerate `docs/FLOW.md` |
| `sox context [--project P]` | the ordered list of files to read for a project (the one read-order step) |
| `sox project ...` | `check`, `init`, `list`, `show`, `adopt`, `migrate`, `explain` (see Projects) |
| `sox modules` | modules by kind: what, when to run, entry commands |
| `sox ext ...` | extension registry (see Extensions) |
| `sox install ...` | generated targets and the agent config install (see Install) |
| `sox compile`, `sox configure` | build the session text per project; choose rules in the browser |
| `sox index [--check]` | regenerate `INDEX.json` from files and module manifests |
| `sox state rotate \| adopt-logs`, `sox backup`, `sox test`, `sox migrate`, `sox shims` | log rotation, config backup, test suite, schema migrations, old-path redirects |

📜 Scripts:

| Tool | Purpose |
|---|---|
| `modules/tools/scripts/risk_score.py` | 0-10 risk score of the current diff -> model tier and effort (`defaults/RISK-RULES.json`, project override `.ai/RISK-RULES.json`) |
| `modules/tools/scripts/routing_log.py`, `modules/tools/scripts/routing_stats.py` | log routing outcomes per project and propose rule tuning |
| `modules/tools/scripts/json_read.py` | read one key or search a big JSON file without loading it whole |
| `modules/tools/scripts/skill_learn.py` | log a correction or failure next to a skill (`LEARNINGS.jsonl`); merges repeats, marks a skill READY for `skill-reflect` |
| `modules/tools/scripts/improvements_check.py` | list ledger items whose `verify` command fails on this machine (report only) |
| `modules/tools/scripts/backup.py` | zip and restore global agent config (never credential files) |
| `modules/tools/scripts/build_index.py` | regenerate `INDEX.json`; `--check` in CI |
| `modules/tools/scripts/check_leaks.py` | block private paths, tokens and local patterns before a push |
| `claude/hooks/guard.py` | PreToolUse guard: destructive git, secrets, project big files and read-only folders |
| `claude/hooks/subagent_log.py` | writes one routing-log line per finished subagent (switch off: `hooks.subagent_log: false`) |

</details>

<details>
<summary><b>🧩 Agents and skills</b></summary>

- 🪆 **Tier agents** (`claude/agents/`): `scout` (cheap search), `implementer` (execution from a spec), `planner` (plans, read-only), `reviewer` (independent review; a finding is CONFIRMED only when reproduced).  
  Codex gets matching profiles generated from `defaults/ROUTING.json`.
- 🧩 **Shared skills** (`skills/`): `spec` (one-form interview ending in `SPEC.md`), `memory-review` (monthly clean-up), `skill-reflect` (turns logged learnings into owner-approved edits of `SKILL.md`), `token-efficient-code`, `gpt-share-read`.
- 🤝 **Claude-only skill** (`claude/skills/`): `usage-optimize` (token and cost analysis with `prompt-analytics`).
- 📜 **On-demand rules** (`defaults/rules/`): code style, commits, review, ROI, routing, safety, security review (business projects only), task gating.

</details>

<details>
<summary><b>📚 Docs</b></summary>

- 🧭 `docs/FLOW.md`: what to run when (flow table, sox commands, directory map).  
  Generated (`sox flow doc`), `sox flow doc --check` keeps it current.
- 📐 `docs/OVERRIDES.en.md`: the per-project override format (files, keys, merge rules, examples).  
  Polish original: `docs/OVERRIDES.md`.
- 📝 `docs/specs/restructure/SPEC.md`: the spec and the record of the 3.0 restructure.
- 💡 `docs/AI-PRACTICES.md`: findings about working with AI agents (what helped, what failed, why).
- 📒 `docs/IMPROVEMENTS.json`: one ledger of every idea we weighed.  
  Each item has a `status` (adopted, rejected, considering), the promise (`expected_result`), our verdict (`result`) and proof (`result_evidence`, `own:` = measured by us).  
  Check it before proposing a plugin or tool again.
- 🔍 `docs/AUDIT-pstack-ecc.md`: why we borrow ideas from pstack and ECC but install neither.
- 🔁 `docs/ROUTER-LOOP.md`: the measure -> route -> learn loop for model choice.
- 💻 `docs/SETUP-NOTES.md`: machine setup notes.

</details>

## 🏷️ Version history

🏷️ Version 4.2 (tag `v4.2`, Diligent Duck): a size norm with a warning, an automatic routing log, a check for unfilled project notes, no leftover compiled folders.  
Version 4.1 (Decent Duck): feature tree, options, rule overrides, hook switches, profile variants.  
Version 4.0 (tag `v4.0`, Dreamy Duck): compiled instructions per project, rule atoms with ids, one `sox` skill, HTML configurator.  
Earlier: version 3.0 (tag `v3.0`): core, defaults, modules, targets, state and local layers.  
The flow, safety rules, adapters and extensions are data you can override per project.  
Earlier tags: `v2.0` (global core, legacy pipeline removed), `v1.2` (last version with the legacy pipeline, branch `legacy`).

## 📄 License

📄 See `LICENSE` and `NOTICE`.
