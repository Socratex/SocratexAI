---
type: pack
title: see-edge
description: Screenshot the owner's open Microsoft Edge tab and look at it
updated: 2026-12-19
---

# see-edge

Screenshot the owner's open Microsoft Edge tab and look at it.

- When: Owner explicitly asks to look at Edge (see edge, look at my browser).
- Default on this machine: enabled (installed).
- Desktop-specific; explicit request only.

Install: `sox pack install see-edge --yes` (symlinks into `~/.claude/skills`, backup first, needs the owner's yes). Plan only without `--yes`.
Remove: `sox pack remove see-edge --yes` (removes only the symlinks; the skill stays in the pack).
