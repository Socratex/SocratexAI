---
type: doc
title: Project overrides
description: Standard format of per-project SocratexAI overrides - which files, which keys, merge rules and examples
updated: 2026-12-01
---

# Project overrides

Polish original: [OVERRIDES.md](OVERRIDES.md) (the Polish file is the source of truth if they differ).

A project keeps only its own facts and overrides. General rules come from SocratexAI. Everything below can be checked with `sox config show --project <path>` (the value and the file it comes from).

## Layer order (the last one wins)
1. `defaults/` and `modules/` (in the SocratexAI repo, you do not edit them)
2. adapter (`defaults/adapters/<adapter>.json`, chosen with the `adapter` key; the old `profile` key still works as an alias with a warning)
3. `local/overrides/` (yours, global, outside the repo)
4. `local/groups/<group>/config.json` (yours, shared by a group of projects; the group comes from `project.json`, base groups from `extends` first, source in `sox config show`: `group`)
5. `<project>/.socratex/config.json` (in the project repo, visible to the team)
6. `local/projects/<key>/config.json` (yours, private, outside the repo; key = project folder name or the `name` field of `project.json`)

Relaxing safety (`safety.allow`) is allowed only from layers 2-4 and 6, not from the project file (5). Such an entry in the project is ignored and reported as an error.

## Files in the project

| File | Purpose |
|---|---|
| `.socratex/config.json` | main configuration (keys below) |
| `.socratex/flow.json` | changes to the flow table (add or remove steps) |
| `.ai/guard.json` | own patterns for the safety hook |
| `.ai/review.json`, `.ai/planning.json` | overrides of the review and planning stage checkers |
| `.ai/RISK-RULES.json` | own diff risk scoring rules (old way: replaces everything, only when the `profiles` and `risk_rules` keys are not set) |
| `AGENTS.md`, `CLAUDE.md`, `INDEX.json` | project facts and rules only; start from `templates/project/` |

Every configuration file has `schema_version` (today `1`). An unknown key is an error naming the file and the key; nothing is silently skipped.

## `.socratex/config.json`

| Key | Meaning |
|---|---|
| `schema_version` | required, `1` |
| `adapter` | `solo` (default: one main agent), `duo` or `yolo` (main agent plus a second agent as subcontractor; only when enabled) |
| `codex` | `enabled`, `review`, `delegate` (whether to use Codex as the second agent; off by default) |
| `stages` | `{"review": {"enabled": false}}` turns a stage off |
| `routing.tier_overrides` | `{"role": "cheap" / "standard" / "high"}` |
| `extensions` | list of enabled extensions (change with `$append`, `$remove`) |
| `preferences` | `{"code": {"files": [...], "load_when": "..."}}` |
| `profiles` | list of profiles from `modules/profiles/<name>/` (for example `["gamedev"]`); each adds its own `RISK-RULES.json` |
| `risk_rules` | list of files with the project's risk rules (path relative to the project root or absolute) |
| `startup.load_rules` | whether `RULES.md` is loaded at start |
| `safety.allow` | relaxing safety rules (owner layers only) |

Example:
```json
{
  "schema_version": 1,
  "adapter": "duo",
  "codex": {"enabled": true, "review": false, "delegate": true},
  "stages": {"planning": {"enabled": false}},
  "extensions": {"$append": ["serena"], "$remove": ["usage-optimize"]},
  "routing": {"tier_overrides": {"implementer": "high"}}
}
```

## Risk rules (`profiles`, `risk_rules`)
`risk_score.py` builds the rules in layers (later wins): `defaults/RISK-RULES.json`, then `modules/profiles/<name>/RISK-RULES.json` for each `profiles` entry, then each file from `risk_rules`.
- Lists (`path_rules`, `ignore_globs`, `code_suffixes`, `test_markers`, `learned`) are appended without duplicates; a path rule with the same name merges the globs and takes the later points.
- Scalar blocks (`levels`, `size`, `missing_tests.points`, `writer`, `docs_only`) are replaced by the later layer.
- Neither key set: the old mode applies, so `.ai/RISK-RULES.json` replaces everything (when it is missing, the defaults apply).
- A missing profile or file is an error naming the path.
```json
{"schema_version": 1, "profiles": ["gamedev"], "risk_rules": ["SocratexAI/RISK-RULES.json"]}
```

## Project knowledge (`project.json`, `group.json`)
`local/projects/<key>/project.json` (`schema_version` 1): `name` (= key = folder name), `summary`, `group`, `path` (repo folder, links the key to the repo), `ticket_prefixes`, `knowledge`: `{"mode": "local" | "repo" | "external", "path": "..."}`. `rules`: list of `{"file", "load_when"}` (file relative to the project's `rules/`; `sox context` shows it as conditional). `local/groups/<group>/group.json`: `name`, `summary`, `extends` (list of base groups: base first, then the group, the last one wins; a cycle or unknown group is an error naming the file and the key), `rules` (as above). An unknown key is an error naming the file and the key. The reading order of knowledge files is returned by `sox context --project <repo>` (from the most general to the most important); description in the README, section Project knowledge hub.

## Merge rules
- Objects merge deeply; plain values and lists are replaced.
- `{"$append": [..]}` appends to a list, `{"$remove": [..]}` removes the given elements (a missing element is not an error). Both can be given together: `$remove` first, then `$append`.
- `{"$delete": true}` removes the whole key (deleting a missing key is not an error).

## Review and planning checkers (`.ai/review.json`, `.ai/planning.json`)
Registry layers: the stage's `checkers.json`, then `local/overrides/stages/<stage>.json`, then the project file, then `local/projects/<project>/<stage>.json`. The later one wins.
```json
{
  "checkers": {"comments": {"enabled": false}, "readability": {"tier": "high", "max_chunk_lines": 100}},
  "add": [{"id": "godot-api", "concern": "...", "scope": "hunk"}],
  "skip_patterns": ["*.generated.cs"]
}
```
Changes show in the "Stage registries" section of `sox config show`.

## Flow (`.socratex/flow.json`)
`steps` is an object: `$remove` (list of ids, a missing id is ignored), `$delete` (list of ids, a missing id is an error) and `$append` (full steps, optionally `before` or `after` with a step id). Removing and appending the same id replaces the step. A step that another step depends on (`needs`) cannot disappear. Check: `sox flow check`.

## Guard (`.ai/guard.json`)
```json
{
  "big_files": ["TASKS.json"],
  "read_only_dirs": ["archive"],
  "blocked_commands": [{"pattern": "godot.*\\.exe", "reason": "uruchamiaj tylko przez skrypt projektu"}],
  "big_file_reader": "jak czytać duże pliki"
}
```
Project patterns are added to the core rules, they do not replace them.

## Verification
- `sox config show --project <path>`: the final result with the source of every value
- `sox flow check`: flow correctness
- `sox project check <path>`: project conformance with the standard
