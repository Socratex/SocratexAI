---
type: pack
title: subsession
description: Create a new empty sub-session (no fork) with a given name and minimal context around the title
updated: 2026-12-19
---

# subsession

Create a new empty sub-session (no fork) with a given name and minimal context around the title.

- When: Owner types /subsession <name> and wants an empty named side session.
- Default on this machine: disabled (not linked anywhere).


Install: `sox pack install subsession --yes` (symlinks into `~/.claude/skills`, backup first, needs the owner's yes). Plan only without `--yes`.
Remove: `sox pack remove subsession --yes` (removes only the symlinks; the skill stays in the pack).
