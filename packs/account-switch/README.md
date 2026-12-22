---
type: pack
title: account-switch
description: Optional skills for moving Claude chats to another account (handoff list and import of exported sessions)
updated: 2026-12-19
---

# account-switch

Nothing to install: both are actions of the `sox` skill, switched off by default.

- `chat-handoff`: writes the list of active chats to `local/handovers/ACTIVE-CHATS.md`.
- `chat-import`: imports `session-export-*.zip` from Downloads into this account (`import_sessions.py`, dry run first).

Use: `/sox chat-handoff`, `/sox chat-import` (switch them on in `compile.actions.enabled`).
Remove: `sox pack remove account-switch --yes` (deletes only the symlinks of older installs, backup first, needs the owner's yes).
