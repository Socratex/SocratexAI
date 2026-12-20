---
type: spec
title: "/sox configure-default: edit the SocratexAI defaults"
description: Configurator mode that writes the lowest config layer (defaults/config.json), reachable only from the SocratexAI project.
updated: 2026-12-20
status: accepted-pending
---

# /sox configure-default

## Goal
The owner sets what "Default" means for every project in one place, with the same page used for projects.
Today a default is spread over built-in tables (load levels, action and extension metadata, hook switches in code); changing it means hand-editing files.

## Out of scope
- A "reset to built-in" button (owner decision: no). Undo = backup zip or git.
- Recompiling all projects after Apply (owner decision: no). Projects see the change at their next `sox compile`/install.
- Changing guard rules, `core/safety.json`, `local/overrides/**` or any project config.
- A separate simplified page (same page, banner only).
- Locked rows (required rules, the safety hooks): they stay fixed in every mode.
- Packs (install/remove change the machine, not config): unchanged, hidden in defaults mode.

## Decisions
1. Target layer = `defaults/config.json`, the lowest config layer, in git. Reason: every project already inherits from it, and the config schema already covers rule load levels (`compile.load`), actions (`compile.actions.enabled`), `extensions`, `profiles`, `hooks` and Flow settings in one writer.
2. Same page, mode `defaults`: `sox configure --defaults` (the action starts exactly this). The page shows a red banner "Editing SocratexAI defaults, not a project". Project-only things are hidden: Default/Custom badges, project layers, project-config path, storage and link info, the pipeline-files path section when it is project data.
3. The session reads the lowest layer as the "current state" (a project with no config) and Apply writes only the keys that differ from the built-in tables (same `plan`/`verify` guards as a project: a wrong guess cannot be saved).
4. Apply = backup (`modules/tools/scripts/backup.py` style zip of the file) then write; no recompile. The agent never writes this file: only the configurator server, after the owner's Apply click (same precedent as `compile.global_load` into `local/overrides/config.json`). The guard stays unchanged.
5. The action is `configure-default`, limited to the project SocratexAI through a new optional field `projects: ["SocratexAI"]` of an entry in `defaults/actions.json`. Elsewhere the resolver answers "disabled" (exit 4) and `/sox list` hides it. SocratexAI = the project whose repo folder is the SocratexAI root (not the name).
6. Version 1 covers everything that has a Default: rule load levels, Flow master and steps, actions, extensions, profiles, hook switches, Flow settings. Existing project overrides stay as they are; a project's Custom badge is unaffected.
7. Commit and push of `defaults/config.json` is the owner's/agent's normal flow afterwards (the file is tracked).

## Acceptance criteria
1. `sox actions resolve "configure-default" --project <SocratexAI root>` returns ACTION configure-default (exit 0).
2. The same command for any other project exits 4 and the action is absent from `sox actions list` there.
3. `sox configure --defaults --project <SocratexAI root>` serves the page with a banner and without project-only UI (no Default/Custom badges, no project layers); `sox configure --defaults` for any other project exits non-zero with a clear message and serves nothing.
4. In defaults mode the page state equals the effective config of a project with no config of its own.
5. Apply in defaults mode writes only `defaults/config.json`: a backup zip exists first, other keys of the file stay untouched, the file stays valid against `core/config.schema.json`.
6. After Apply, a project with no own config resolves every changed item to the new value (rule level, action on/off, extension, hook switch, Flow setting); a project that overrides the same key keeps its own value.
7. No change is made for an item set back to its built-in value (the key is removed, not written).
8. Locked rows have no control in defaults mode and cannot be written (server rejects with 422).
9. The mode cannot write any file other than `defaults/config.json` (path comes from the server, never from the client; test with a hostile body).
10. Existing configurator tests stay green; new tests cover 1-9.

## Edge cases
- `defaults/config.json` has invalid JSON: Apply refuses with 409 and the path, writes nothing (as `_machine_wide_text`).
- The file changed on disk since the page loaded: refuse with 409 (the file hash check used for options apply).
- Owner picks a value equal to the built-in: key is dropped (criterion 7).
- No SocratexAI root (run from a copy): `--defaults` refuses.
- Apply with no change: "nothing to save", no backup.
- A `defaults/config.json` key set by the owner by hand that the page does not manage (for example `safety`): kept byte-for-byte as data; never rewritten.

## Verification
- Tests: `pytest -q tests/test_configurator.py tests/test_actions.py` plus new `tests/test_configure_default.py` (state, apply, hostile path, 409 cases, projects restriction).
- Manual: `/sox configure-default`, toggle one rule level and one action, Apply, check `git diff defaults/config.json`, then `sox compile` in a project without own config and see the change in its compiled file; a project with its own override keeps its value.

## Risks and assumptions
- Assumption: the config layer merge gives a deeper layer's `compile.load.ids` precedence over `defaults/load-levels.json` and below the project config (per the load-level order in `docs/specs/compiled-config/CONFIGURATOR.md`). Verify first; if a key is not honoured the spec needs a change.
- Risk: the file is guard-protected; the writer being a server the agent started is a thin boundary. Mitigation: the write happens only on the owner's Apply click, with backup, to this one path; it is the existing precedent. If the owner prefers a hard separation, run the server from a separate terminal.
- Risk: a default change affects every project at the next compile. Mitigation: the banner says so; no automatic recompile.
- Risk: size. Version 1 spans several domains; implement in this order (each step shippable): action + resolver `projects` field, mode plumbing and banner, rule levels, actions/extensions/hooks, Flow settings.
