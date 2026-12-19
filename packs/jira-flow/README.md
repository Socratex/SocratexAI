---
type: pack
title: jira-flow
description: Seven-phase collaboration flow for ticketed Jira work (ticket and dependencies, PLAN, alignment, implementation, review, checks, PR and depl
updated: 2026-12-19
---

# jira-flow

Seven-phase collaboration flow for ticketed Jira work (ticket and dependencies, PLAN, alignment, implementation, review, checks, PR and deployment plan); renamed from plan-com-flow.

- When: Owner pastes a Jira ticket link or starts a new ticketed task and wants the standard ticket flow.
- Default on this machine: disabled (not linked anywhere).
- Needs the Atlassian MCP connector for reading tickets.

Install: `sox pack install jira-flow --yes` (symlinks into `~/.claude/skills`, backup first, needs the owner's yes). Plan only without `--yes`.
Remove: `sox pack remove jira-flow --yes` (removes only the symlinks; the skill stays in the pack).
