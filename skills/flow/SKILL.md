---
name: flow
description: Run the Flow pipeline for a task - documentation inject, translator, surveys, INTENTION, SPEC and PLAN files, design checks, build, tests, review checks, review, documentation update, SUMMARY. Use on /sox flow, when the owner asks for the full gated way of working, when the owner said yes to the Flow offer for a big task, or when Flow is always on and the task is non-trivial.
---

# 🧭 Flow (pipeline)

The steps are the rules `flow.*` in `defaults/rules/FLOW-PIPELINE.md`; the project's compiled instructions carry the ones that are switched on, plus a `Flow settings` line. Never run a step that is off.

## Start
1. Read the `Flow settings` lines (small tasks, documentation channels, where the files go). Not in your context: run `python3 "$SOCRATEX_HOME/core/sox" flow settings --project "$PWD"`. Run every step except the ones the instructions name as switched off.
2. Task size: trivial or small and the setting is `skip`: do it directly. `ask`: ask once. `lite`: only PLAN, implementation, automated tests. `run` or an explicit owner request: the full pipeline.
3. Resolve where each file goes before writing it: `python3 "$SOCRATEX_HOME/core/sox" flow paths --project "$PWD" --kind <kind> --name <short-name> [--new]`. Kinds: `intention` and `summary` (in `_intentions/`), `task-intention`, `spec`, `plan` (in the task folder). `path: null` means: do not write the file, summarize in chat only.
4. `--new` only for the first file of a new intention or task: an existing folder of that name then gets a suffix (`-2`). Take the folder from the returned `path`; for the other files of the same task pass the same `--name` plus that suffix (for example `demo-2`), without `--new`. `exists: true` on a file you did not write yourself means the name is taken by another task: stop and pick another name.

## Order
- Once per intention: documentation inject, translator, PRE-INTENTION survey, INTENTION file, task split.
- Per task: design checks, PRE-SPEC survey, SPEC, PRE-PLAN survey, PLAN, swarm check, implementation, automated tests, manual tests, review checks, acceptance tests, criteria check, post-implementation review, documentation update.
- Once per intention at the end: SUMMARY.
- Never skip ahead: a missing result sends you back to the step that makes it. A step that is off is skipped, and the next one reads from the conversation.

## Files
- Group intention (more than one task): `_intentions/<y-m-d_name>/INTENTION.md` with a `## Tasks` list. Each task folder holds a unit INTENTION with `parent:` pointing to the group, plus SPEC and PLAN.
- One task only: skip the split. Still write both: the intention in `_intentions/` (it lists the one task) and the unit INTENTION in the task folder.
- Write frontmatter (`type`, `title`, `description`, `updated`) in every file. Summarize each file in chat in a few lines.

## Details per step
Read the rule `flow.<step>` for what the step does; do not work from memory.

## Report
UCE profile. After each step one line: step, result, next step. Surveys and acceptance end with one ❓ question.
