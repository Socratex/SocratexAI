---
type: pack
title: account-switch
description: Optional skills for moving Claude chats to another account (handoff list and import of exported sessions)
updated: 2026-12-19
---

# account-switch

Not installed by default (each installed skill adds its description to every session).

- `chat-handoff`: writes the list of active chats to `local/handovers/ACTIVE-CHATS.md`.
- `chat-import`: imports `session-export-*.zip` from Downloads into this account (`import_sessions.py`, dry run first).

Install: `sox pack install account-switch --yes` (symlinks into `~/.claude/skills`, backup first, needs the owner's yes).
Remove: `sox pack remove account-switch --yes` (removes only the symlinks).
