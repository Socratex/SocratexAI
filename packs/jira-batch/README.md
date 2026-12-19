---
type: pack
title: jira-batch
description: Create or edit many Jira issues in one go (parent task plus subtasks, or bulk edit) through the Atlassian MCP from a table or proposal file
updated: 2026-12-19
---

# jira-batch

Create or edit many Jira issues in one go (parent task plus subtasks, or bulk edit) through the Atlassian MCP from a table or proposal file.

- When: Owner hands over a list of tickets to create or update (batch Jira, subtasks).
- Default on this machine: enabled (installed).
- Needs the Atlassian MCP connector.

Install: `sox pack install jira-batch --yes` (symlinks into `~/.claude/skills`, backup first, needs the owner's yes). Plan only without `--yes`.
Remove: `sox pack remove jira-batch --yes` (removes only the symlinks; the skill stays in the pack).
