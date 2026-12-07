# task-bar

Claude Code desktop mod: one progress row per running task above the chat prompt, in the style of `usage-band`.

Row (left-aligned, three columns shared by all rows): `<title>` | `<bar> <done>/<total>` | `<current step>`. Title column is the longest title, capped at 28 chars. The terminal text row keeps ` · ` before the step. A failed task is red. Rows are stacked oldest first; the bar color cycles through four hues. No state file means no rows and nothing extra is drawn.

## Minimize / maximize

The first row ends with a `▲` button (collapse). Both buttons sit at the far right of the band (a childless `<Box flexGrow={1} />` spacer between the Svg and the Button, row width 100%). Collapsed, the bar is one row: `N tasks` (`1 task` for one; red if any task failed, nothing else) on the left and a `▼` button (expand) on the right. The flag is the file `<progress dir>/.collapsed` (exists = collapsed), read on every poll and shared by all sessions. The button writes it (`$.fs.write`), expanding writes `0` (the runtime has no `$.fs.remove`), which means expanded. No rows: nothing is drawn. On the terminal the same line is drawn as text spans and the button appears only if the surface offers `Button`.

## File contract

Written by `modules/tools/scripts/progress.py`, one JSON per task in `$SOCRATEX_PROGRESS_DIR` (default `~/.socratex/progress/`):

`id`, `title`, `project`, `steps` (list), `done`, `current`, `status` (`running` or `failed`), `updated` (seconds since the epoch).

- A finished task's file is deleted by `progress.py finish`; its row disappears at the next poll (about 1 s).
- Files with `updated` older than 30 minutes are ignored (the mod never deletes files; `progress.py gc` does).
- Unreadable or half-written files are skipped until the next poll.

## What it can reach

Reads the progress directory only (`$.fs.list`, `$.fs.read`, `$.env.get` for the dir). Writes only the `.collapsed` flag. No network, no processes.

## Install (owner approves)

Not installed by the agent. To try it without installing: `claude --plugin-dir <repo>/claude/mods/task-bar`.
To install permanently, follow the same route as the other mods in `claude/mods/` (see `flow-panel/README.md`).

## Stacking with usage-band (unverified until installed)

`usage-band` answers `AbovePrompt` on desktop without calling `next`. This mod calls `next(e)` first and wraps the result: `<Box column>{original}{rows}</Box>` (rows below the usage band), and returns `next(e)` untouched with no rows. Whether both mods show at once depends on handler order, which is unverified.

Manual check:

1. Install both mods and restart the session.
2. `python modules/tools/scripts/progress.py start --title Demo --steps "a,b,c"`.
3. Expect the Demo row above the usage band within about 2 s. If only one of them shows, swap the plugin order and retry; if still wrong, report it.
4. `progress.py step --id <id>` moves the bar; `progress.py fail --id <id>` turns the row red; `progress.py finish --id <id>` removes it.

## Tests

`claude plugin test claude/mods/task-bar` (unit tests of parsing, stale filter, ordering, bar math, failed state, empty case). `claude plugin validate claude/mods/task-bar` checks the manifest and types.

## Findings: click to session (tested 2026-12-04)

Goal was a row that switches the desktop app to the session of its task. It does not work with the mod API available today.

- `Button` with `onPress` works (the collapse toggle uses it).
- `Link` with `href="#local_<uuid>"` draws text but a click does nothing (also no effect with a pure `href` and no extra props).
- `Markdown` with `[title](#local_<uuid>)` made the whole mod stop drawing (render error, not catchable in the handler).
- No session switch in the API: `$.session.open`, `$.session.switch`, `$.session.focus` and `$.ui.navigate` do not exist (called with the current session id: "is not a function").
- `$.ui.resolve(e)` offers: Box, Text, Button, Input, Select, Svg, Link, Code, Markdown, Progress, Client, Shader, Raster, Image.
- Session ids: `$.session.id()` is the engine id and changes after `/clear` or compaction. The app uses `local_<uuid>`, mapped to the engine id by `cliSessionId` in `claude-code-sessions/**/local_*.json` (see flow-panel `hooks/sources.ts`).

Not tried: handlers on `Link` other than guessed names (`onPress`, `onClick`, `onNavigate` were passed in an early probe, no effect seen), `Client`, `Image`, `Progress`. Retry when the mod API changes.
