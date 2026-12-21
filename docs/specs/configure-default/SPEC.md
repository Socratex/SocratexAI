---
type: spec
title: "Configurator manifest and /sox configure-default"
description: One JSON manifest describes the whole configurator page and the install step; configure-default edits its defaults; configure renders it and compiles the owner's choices.
updated: 2026-12-21
status: accepted
---

# Configurator manifest and `/sox configure-default`

## Goal
One file, `defaults/configurator.json`, is the single source of data for the configurator: what exists, where it lives, how it is shown, its default, whether it can be edited.
`configure` renders the page from it, takes the owner's choices from local and project settings, then compiles them into global and project AI settings and installs hooks, plugins and packs.
`configure-default` (only in the SocratexAI project) edits the default values of that same file, so "what is default" has its history in git.

## Out of scope
- Rule text, skill text and other instructions: they stay in markdown. The manifest only names the files and ids.
- Local and project settings: unchanged (`local/overrides/config.json`, project `config.json`). They hold the owner's choices, never the shape.
- Hard safety locks (required rules, safety hooks, guard rules): stay in code. The manifest can lock more, never unlock these.
- Recompiling all projects after `configure-default` (owner decision: no) and a reset button (owner decision: no).
- Rewriting the compiler output format: compiled files stay as they are.

## Model
One entry per thing, keyed by id. A thing = rule, file block, action, hook, extension, profile, pack, visual switch, flow setting.

Fields of an entry:
- `id`, `kind`, `section` (place in the tree), `order`
- `source`: path of the markdown (rule file or heading id, skill folder, pack folder, script) the entry points at
- `title`, `description`, `tooltip` (UCE text, shown as is)
- `mode`: how it is chosen (`level` always/on-demand/off, `switch` on/off, `toggle`, `choice`)
- `default`: the value when nobody chose
- `editable`: false = no control, and the server rejects a write
- `requires`, `conflicts`, `required`
- `install`: what the install step does for it (hook wiring, plugin, pack script), absent for pure rules

Top-level: `tree` (sections, icons, summaries) and `entries`.
Resolution of a value: project config, then local overrides, then `default` in the manifest, then the built-in value of the source.

## Decisions
1. File `defaults/configurator.json`, tracked in git. Reason: the history of defaults is the git history of one file.
2. Markdown stays the instruction source; the manifest points at it. Markers in markdown shrink to the id; the manifest owns title, requires, conflicts, level, tooltip (phase 3, with a test that every marker id has an entry).
3. `configure` renders only from the manifest plus choices. The server is the single reader (`core/manifest.py`); the page never reads sources itself.
4. `configure-default`: `sox configure --defaults`, page with a red banner "Editing SocratexAI defaults, not a project", project-only UI hidden. Apply changes only `default` and `editable` of existing entries (never `tree`, never ids, never `source`), with a backup first, no recompile.
5. Action limited to SocratexAI by a new optional `projects: ["SocratexAI"]` in the action entry. Elsewhere the resolver exits 4 and `/sox list` hides it. SocratexAI = the project whose repo folder is the SocratexAI root.
6. `editable: false` is enforced by the server (422) and by the compiler (a project choice for such an id is ignored and reported).
7. Adding structure does not break defaults: `sox manifest sync` appends entries for ids found in the sources but missing in the manifest, with automatic values; entries whose source is gone are reported, never deleted silently. A test fails on an unregistered id.
8. Compile and install read the manifest: `sox compile` turns manifest plus choices into compiled files as today; `sox install` wires hooks and installs plugins and packs listed with `install` data. Both stay explicit commands (no side effects on Apply of `configure-default`).
9. The manifest file is not guard-protected. Safety does not depend on it (decision above on hard locks).
10. Phase 3, markers: a tracked marker is `<!-- rule: id -->`, plus `overrides=<id> mode=replace|append` where it is an override (a per-project fact of a project or group file, so it stays in the marker). `required`, `shared`, `switch`, `requires`, `conflicts` and `title` are fields of the manifest entry; the compiler and the page read them there (`rules.manifest_facts`). Entries of owner-private sources (`local/`, not tracked) are never in the manifest: their marker attributes still work as a fallback, and an id with a tracked entry ignores any such attribute in its marker, so one rule never has two sources. `sox manifest sync` seeds a new entry from the marker attributes once; the test "a tracked marker is the id only" then asks to strip them. Tests: every tracked marker id has an entry; tracked markers carry no moved attribute.
11. Phase 4, options and flow settings: kinds `extension`, `profile`, `hook`, `flow-setting`. Ids carry the kind (`extension.spec`, `hook.guard`, `profile.gamedev`, `flow-setting.small_tasks`, `flow-setting.files.spec`) because a plain name may be a rule or action too. `default` is required and always stored (a switch has no built-in value; a flow file default is the object `{where, path, commit}`). `title` and `description` are seeded once by `sync` from the source and then owned by the entry (like rules); the row on the page reads them there. `editable: false` is enforced by the server (422 on an options or Flow save that changes the saved value) and by the config resolver (`core.resolve` restores the default and returns `notes`; `hookswitch.enabled` ignores a choice). Safety hooks (`switch: false` in `hooks.json`) are locked by code whatever the entry says. A pack is not an option row (phase 5, decision 13); machine-wide visual switches stay hidden in defaults mode (they are not manifest entries).
12. What stays where. Deleted: `default_enabled` in shipped `modules/extensions/*.json` (the field stays allowed only in the owner's private `local/extensions`, which has no entry), the run-time default-on in `hookswitch`, `DEFAULT_SMALL`, `DEFAULT_CHANNELS`, `DEFAULT_PATHS` in `flowcfg`, the `default` annotations in `flow-files.schema.json`. Kept because they are structure, not defaults: the sequence of steps in `defaults/flow.json`, hook `switch`, `locked` in `defaults/hooks.json` (`event` and `wired` moved to the manifest in phase 5, decision 13), the allowed values (`SMALL_TASKS`, `WHERE`, ...) in `flowcfg`. `manifest.FLOW_SEEDS` is read only by `sync` (to write a new entry) and by a bare checkout without a manifest; the same holds for the hook default `true` and the private extension field. Profile variants have no default entry (a variant is a project choice with no shared default).
13. Phase 5, install data: kinds `hook`, `plugin` and `pack` carry an `install` object, read through `core/installdata.py` (validated by the manifest loader). Hook: `{event, wired, matcher?, timeout?, script?}`; `installdata.hook_settings` builds the `hooks` part of the settings fragment (events in a fixed order, hooks of one event in manifest order). Plugin (entries `plugin.codex`, `plugin.flow-panel`, `plugin.lot-map`, `plugin.usage-band`): `{pref?, visual?, marketplaces?, enabled?, plugin_dir?, plugin_configs?, suggest?}`; `pref` is the install question, `visual` the `sox visual` switch, `suggest` the commands only printed after an install. Pack (`pack.<name>`): `{changes_config, installs, scripts: {install, remove}, entry?}`; the entry has no title or description (they stay `what` and `when` in `pack.json`). Deleted: `event` and `wired` in `defaults/hooks.json`, `hooks`, `extraKnownMarketplaces`, `enabledPlugins` and the plugin dir in `claude/settings.json`, `SUGGESTED_MODS` in `install.py`, `changes_config`, `installs`, `commands` (derived text) and `entry` in every `pack.json`. Kept: `name`, `what`, `when`, `skills`, `needs`, `default` in `pack.json` (they describe the pack, not its install), the fixed part of `claude/settings.json` (env, permissions, compaction), the install questions and `PREF_DEFAULTS` in `install.py` (the owner's answers, not data). `sox pack` refuses a pack with no entry (so a backup is never skipped by a missing field); `sync` seeds a new pack with `changes_config: true` and the scripts found, a new hook with `wired: false`; plugins are hand-owned (no source to scan). `sox install --plan` and `--yes` behave as before: the plan, the backup and the owner's yes are unchanged, and the data only changed place.

## Phases (each shippable)
1. Manifest, reader, validator, `manifest sync`; rule levels and actions move in (from `load-levels.json` and action metadata); `editable` enforced; `configure-default` and the `projects` field. `features.json` becomes the `tree` section.
2. Titles, descriptions and tooltips move in (today derived from rule text and strings in the page).
3. (done) Rule markers shrink to ids; `requires`, `conflicts`, `required` come from the manifest.
4. (done) Extensions, profiles, hooks and flow settings move in.
5. (done) Install data: hooks, plugins, packs are installed from the manifest.

## Acceptance criteria (phase 1)
1. `defaults/configurator.json` validates against a schema; the loader rejects a missing source file and a duplicate id.
2. The page in `configure` shows the same rows, tree and default levels as before the migration (a snapshot test over `/api/state` before and after).
3. `sox manifest sync` adds a new rule id with a default entry and changes nothing else; running it twice changes nothing.
4. A test fails when a rule id found in sources has no entry.
5. `sox actions resolve "configure-default" --project <SocratexAI root>` exits 0; for any other project exits 4 and the action is absent from the list.
6. `sox configure --defaults` on SocratexAI serves the page with the banner and without project-only UI; on any other project it exits non-zero and serves nothing.
7. Apply in defaults mode writes only `defaults/configurator.json`, only `default` and `editable` of existing ids, after a backup, leaving every other byte as is; the file stays valid.
8. A project with no own choice resolves a changed default to the new value at its next compile; a project that chose the same id keeps its choice.
9. An entry with `editable: false` has no control on the page; a write for it returns 422; a project config naming it is ignored with a message.
10. Hard-locked rows stay locked even when the manifest says `editable: true`.
11. A hostile request body cannot make the server write any other path.
12. All existing tests stay green.

## Edge cases
- Manifest invalid JSON or schema: every command refuses with the path and the first errors; nothing is written.
- Manifest changed on disk since the page loaded: Apply refuses (409), as the options apply does with its file hash.
- Owner sets a default equal to the built-in value: the field is dropped, not stored.
- An entry whose `source` is gone: the page shows it as "missing source" and `compile` skips it with a warning; `sync` reports it.
- Two entries claim one id or one source marker: loader error.
- `--defaults` from a copy of the repo that is not the SocratexAI root: refuses.

## Verification
- `pytest -q tests` with new `tests/test_manifest.py` (loader, sync, resolution order, editable) and `tests/test_configure_default.py` (state, apply, 409, hostile path, `projects` restriction).
- Manual: `/sox configure-default`, flip one rule level and one `editable`, Apply, read `git diff defaults/configurator.json`; run `/sox configure` in a project without own choices and see the new default and the missing control.

## Risks and assumptions
- Size: this replaces several data sources (rule markers, `features.json`, `load-levels.json`, action and extension metadata, `hooks.json`). The phases keep the old sources working until each moves; a phase is done only when its old source is deleted, so two sources never stay in parallel.
- Assumption: compiled output of existing projects stays byte-identical after phase 1 (checked by the snapshot test and a compile diff).
- Risk: markdown markers and the manifest hold the same facts during phases 2-3. Mitigation: a test compares them until phase 3 removes the markers.
- Risk: the install step (phase 5) edits agent configuration (hooks, plugins). It runs only through `sox install --yes` after a backup and the owner's yes, as the safety rules require.
