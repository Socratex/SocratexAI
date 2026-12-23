---
type: pack
title: account-switch
description: Optional skills for moving Claude chats to another account (handoff list and import of exported sessions)
updated: 2026-12-19
---

# account-switch

Nothing to install: one action of the `sox` skill, available in every project (locked on).

- `/sox account-switch save`: writes the list of active chats to `local/handovers/ACTIVE-CHATS.md` and exports the chosen ones.
- `/sox account-switch load`: imports `session-export-*.zip` from Downloads into this account (`import_sessions.py`, dry run first).

Remove: `sox pack remove account-switch --yes` (deletes only the symlinks of older installs, backup first, needs the owner's yes).
