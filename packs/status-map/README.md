---
type: pack
title: status-map
description: Interactive status tree (STATUS-MAP.html) growing from the centre: phases, tasks, done, open, blocked by whom, doable now. Ships the extensi
updated: 2026-12-19
---

# status-map

Interactive status tree (STATUS-MAP.html) growing from the centre: phases, tasks, done, open, blocked by whom, doable now. Ships the extension manifest (extension.json, catalog data, not enabled).

- When: Owner asks for a status tree or map (/status-map, status map, what is done and what blocks).
- Default on this machine: enabled (installed).
- Uses the core script `modules/tools/scripts/status_map.py` (stays internal).

Install: `sox pack install status-map --yes` (symlinks into `~/.claude/skills`, backup first, needs the owner's yes). Plan only without `--yes`.
Remove: `sox pack remove status-map --yes` (removes only the symlinks; the skill stays in the pack).
