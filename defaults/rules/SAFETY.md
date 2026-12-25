---
type: rules
title: Safety of configuration changes
description: What counts as agent configuration, rollback and guard rules (the backup and consent rule itself is in RULES Safety).
updated: 2026-12-24
---

<!-- rule: safety.config-changes
why_on: Without it the agent does not know what counts as configuration or how to undo a change.
title: 🔒 Config change safety
description: What counts as agent configuration, how to roll back, which rules the guard protects.
section: safety.rules
covers: ["What counts as agent configuration", "How to roll back", "Rules the guard protects", "Auto mode conditions"]
when: changing agent configuration, hooks, permissions, MCP servers or installed tools
-->
# 🔒 Safety of configuration changes

- Configuration means: `~/.claude/settings*.json`, `~/.codex/config.toml`, hooks, permissions, MCP servers, plugins, installed CLI tools, scheduled tasks and environment variables.
- The backup zips the global config without credentials into `~/claude-backup/`. Installs from the internet: name, publisher and purpose first.
- Rollback: `python $SOCRATEX_HOME/modules/tools/scripts/backup.py --restore <zip>`.
- Guard rules are data: `core/safety.json` names each rule (`destructive-git`, `git-add-all`, `secret-files`, `ledger-dumps`, `refs-read-only`, `project-read-only-dirs`, `project-blocked-commands`, `safety-config-edits`). Only an owner layer relaxes one (`safety: {allow: [id]}` in the `yolo` profile, `local/overrides/config.json` or `local/projects/<name>/config.json`); a project file's `safety.allow` is ignored and reported. `sox config show` lists relaxed rules first; changes are logged in `state/safety-log.jsonl`.
- The guard denies agent edits of `core/safety.json`, `local/overrides/**`, `local/projects/**`, `defaults/config.json`, `defaults/adapters/**` and any `.socratex/config.json`; only the owner edits them by hand (or sets `SOCRATEX_GUARD_ALLOW_SAFETY_EDIT=1` for one session).
- `sox install --plan` shows what the installer would change, `sox install --yes` applies it after a backup; `modules/tools/scripts/install.py` is the only writer of the generated entry files and links; rerun it instead of editing them by hand.
- Permission mode `auto` only while the guard hook works and a fresh backup exists.
