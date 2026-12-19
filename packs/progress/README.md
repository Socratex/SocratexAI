---
type: pack
title: progress
description: Task progress bar: skill plus progress.py (single writer of the state files the task-bar mod draws above the chat)
updated: 2026-12-19
---

# progress

Task progress bar: skill plus progress.py (single writer of the state files the task-bar mod draws above the chat).

- When: Owner asks for a progress bar (/progress), or a medium or big task should show visible steps.
- Default on this machine: disabled (not linked anywhere).
- Needs the `panel-stack` pack (side pane) and the `claude/mods/task-bar` mod to draw the rows; `sox pack install panel-stack --yes` first.
  Router use: `progress.py start --title <short> --steps a,b,c` keeps the printed id (one task = one id, pass it in every brief), `step --id <id>` after each reported step, `finish --id <id>` right before the commit, `fail --id <id>` on a failed gate. Never write the state files by hand. Delegated agents run `step --id <id> --no-advance --current "<label>"` only when their brief carries an id.

Install: `sox pack install progress --yes` (symlinks into `~/.claude/skills`, backup first, needs the owner's yes). Plan only without `--yes`.
Remove: `sox pack remove progress --yes` (removes only the symlinks; the skill stays in the pack).
