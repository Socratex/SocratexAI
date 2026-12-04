# task-bar

Claude Code desktop mod: one progress row per running task above the chat prompt, in the style of `usage-band`.

Row (left-aligned, three columns shared by all rows): `<title>` | `<bar> <done>/<total>` | `<current step>`. Title column is the longest title, capped at 28 chars. The terminal text row keeps ` · ` before the step. A failed task is red. Rows are stacked oldest first; the bar color cycles through four hues. No state file means no rows and nothing extra is drawn.

## File contract

Written by `modules/tools/scripts/progress.py`, one JSON per task in `$SOCRATEX_PROGRESS_DIR` (default `~/.socratex/progress/`):

`id`, `title`, `project`, `steps` (list), `done`, `current`, `status` (`running` or `failed`), `updated` (seconds since the epoch).

- A finished task's file is deleted by `progress.py finish`; its row disappears at the next poll (about 1 s).
- Files with `updated` older than 30 minutes are ignored (the mod never deletes files; `progress.py gc` does).
- Unreadable or half-written files are skipped until the next poll.

## What it can reach

Reads the progress directory only (`$.fs.list`, `$.fs.read`, `$.env.get` for the dir). No writes, no network, no processes.

## Install (owner approves)

Not installed by the agent. To try it without installing: `claude --plugin-dir <repo>/claude/mods/task-bar`.
To install permanently, follow the same route as the other mods in `claude/mods/` (see `flow-panel/README.md`).

## Stacking with usage-band (unverified until installed)

`usage-band` answers `AbovePrompt` on desktop without calling `next`. This mod calls `next(e)` first and wraps the result: `<Box column>{rows}{original}</Box>`, and returns `next(e)` untouched with no rows. Whether both mods show at once depends on handler order, which is unverified.

Manual check:

1. Install both mods and restart the session.
2. `python modules/tools/scripts/progress.py start --title Demo --steps "a,b,c"`.
3. Expect the Demo row above the usage band within about 2 s. If only one of them shows, swap the plugin order and retry; if still wrong, report it.
4. `progress.py step --id <id>` moves the bar; `progress.py fail --id <id>` turns the row red; `progress.py finish --id <id>` removes it.

## Tests

`claude plugin test claude/mods/task-bar` (unit tests of parsing, stale filter, ordering, bar math, failed state, empty case). `claude plugin validate claude/mods/task-bar` checks the manifest and types.
