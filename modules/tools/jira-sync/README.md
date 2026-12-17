---
type: doc
title: jira-sync
description: Local Jira mirror with pull, diff and push; one tool for every project and device
updated: 2026-12-17
---

# jira-sync

Three folders per scope: `actual/` (Jira now, written by pull), `desired/` (edit this), `base/` (Jira at last sync, used to tell your edits from Jira's).

## Per device (once)
`sox jira init` asks for email and API token, writes `~/.config/jira-sync/credentials.json` (mode 600). Alternative: env `JIRA_EMAIL`, `JIRA_API_TOKEN`, `JIRA_BASE_URL`.

## Per scope (any project)
- `sox jira pull <scope> --jql "parent = ABC-7 OR key = ABC-7"` (JQL saved on first pull)
- edit `desired/<KEY>.json`; new issue = `desired/NEW-x.json` with `project`, `issuetype`, `summary`
- `sox jira diff <scope>`
- `sox jira push <scope>` (dry run), then `--apply`

Scopes live in `local/tickets/jira-sync/<scope>/` (or `--root DIR` before the command, env `JIRA_SYNC_ROOT`). Use a scope name per project, e.g. `mle`. `local/` is outside git: copy it to move to another device, or re-run pull.

## Rules
- Only title, description, status, assignee, labels are written; only the fields you changed.
- A field changed on both sides is a conflict and is skipped.
- the employer: the agent never runs `push --apply`; the owner does.
- Description format: wiki markup, see the Jira ticket format preference.
