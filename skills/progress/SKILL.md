---
name: progress
description: Drive the task progress bar (rows drawn above the chat by the task-bar mod). Use on /progress, when the owner asks for a progress bar ("pasek postępu", "progress rows", "pokaż postęp zadania"), or at the start of a medium or big task. Not for trivial tasks.
---

# Task progress bar

Goal: the owner sees the steps of a running task and the current one, without reading the chat.
Script: `modules/tools/scripts/progress.py`. State: `~/.socratex/progress` (override: env `SOCRATEX_PROGRESS_DIR`).
The `task-bar` mod draws one row per task above the chat. The up/down button collapses or expands the rows (state in `.collapsed`). Rows not updated for 30 min are removed.

## When
- Yes: medium or big task, or the owner asks.
- No: trivial task, one-line answer.

## Router flow
1. Planner returns `PROGRESS_STEPS: [...]` with its plan.
2. Router joins the steps with commas (short names, no commas inside, at most 25 chars each) and runs `start`. It prints the id.
3. Put the id in every subagent brief.
4. After each reported step, router runs `step --id ID`.
5. Failed gate: `fail --id ID --reason R`.
6. Before the commit: `finish --id ID`.
- Subagents never advance the bar: only `step --id ID --no-advance --current "label"`.

## On /progress in a session that is already working
Do not ask for steps: read them from what the session is doing.
1. This session: build 3-7 short steps from the task list or plan in progress (`update_plan` items, current plan, or what the last messages show). `start --title <task> --steps ... --project <repo>`, then `--set-done N` for the steps already finished and `--current` for the running one. Keep the id; advance it as you work. Already started in this session: reuse its id (`list`), never start a second row.
2. Sub-sessions: when this session started other sessions for separate pieces of work (linked sessions: `list_sessions {"linked": true}`, or the ones named in this conversation), give each its own row. Title = the session title, `--id` = `sub-<short name>`, steps = that piece's steps (from its brief), `--set-done` from its state. Put the row id in the follow-up message to that session so it can advance its own row (`step --id ID`).
3. Keep rows in sync: on each note from a sub-session run `step` (reported a step), `fail` (blocked or failed) or `finish` (done and checked). The parent row finishes last.
4. No sub-sessions and no plan to read: say so in one line and ask for the steps. Do not invent rows.

## Commands
- `start --title T --steps "a,b,c" [--project P] [--id ID]`
- `step --id ID [--current LABEL] [--no-advance] [--set-done N]`
- `fail --id ID [--reason R]`
- `finish --id ID`
- `list [--json]`
- `gc`

Call it with the stable Python from `local/profile.md` and `$SOCRATEX_HOME`. Never hardcode a user path in repo files (the leak check blocks `C:/Users/<name>`).

## Example
```
PY=<stable python from local/profile.md>
ID=$($PY "$SOCRATEX_HOME/modules/tools/scripts/progress.py" start --title "Add login" --steps "Plan,Implement,Test,Review")
$PY "$SOCRATEX_HOME/modules/tools/scripts/progress.py" step --id "$ID"
$PY "$SOCRATEX_HOME/modules/tools/scripts/progress.py" finish --id "$ID"
```

## Gotchas
- The mod must be installed from the local marketplace; without it nothing is drawn.
- The bar redraws after `/reload-plugins`.
- One task = one id. Do not reuse an id for a new task.
- No ETA: the bar shows steps, not time.
