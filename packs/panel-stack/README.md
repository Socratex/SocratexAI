---
type: pack
title: panel-stack
description: Work map (lot-map) and Flow stacked in one desktop side pane via side-stack
updated: 2026-12-19
---

# panel-stack

Builds `side-stack` and a patched `lot-map` from pinned upstream sources (third-party code, MIT; read it first) into `~/claude-mods/sox-local` and installs them with `claude plugin`. Writes `~/.config/side-stack/config.json` (order lot-map, flow-panel). Upstream lot-map is uninstalled (it would draw twice).

- Default on this machine: enabled (already set up; `sox pack run panel-stack --check`).
- Needed by the `progress` pack.
- The core installer (`install.py`, preference `panel_stack`) imports this file from here.

Install: `sox pack install panel-stack --yes` (backup first, needs the owner's yes; needs git and the claude CLI).
Remove: `sox pack remove panel-stack --yes` (uninstalls both plugins and deletes the local marketplace; `config.json` is kept).
