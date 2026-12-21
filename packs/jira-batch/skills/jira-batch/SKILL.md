---
name: jira-batch
description: Create or edit many Jira issues in one go (a parent task plus subtasks, or a bulk edit) through the Atlassian MCP, from a table or proposal file. Use when the owner says "dodaj te zadania do Jiry", "zrób subzadania", "batch Jira", or hands over a list of tickets to create or update.
---

# jira-batch

Bulk create or edit Jira issues with the Atlassian MCP tools (`mcp__<atlassian>__createJiraIssue`, `editJiraIssue`, `getJiraIssue`, `getJiraIssueTypeMetaWithFields`, `getJiraProjectIssueTypesMetadata`, `searchJiraIssuesUsingJql`). Tools are deferred: load them first with `ToolSearch` (`select:` the names, alone in its message).

## Rules
- Writing to Jira is outward-facing. Create only when the owner asked in this conversation (a plan file alone is not a yes). Never delete or transition issues unless asked.
- Never invent fields, people or dates. Take them from the owner's source file; mark gaps.
- Language of ticket text: the language the owner names (the employer Jira is English). Description style: the reply profile (UCE) when the owner asks for it.

- Granularity (owner, 2026-12-01): group work into a few larger tickets (a handful per phase), not one ticket per small task. List the fine-grained items inside the description as a checklist. Propose the grouping before creating.
- In chat, name tickets by title, never by key.
- Description format (owner, 2026-12-01, example ABC-31): first line one plain sentence (no emoji, no dates, no working-day counts); then one `*` bullet per work item with no leading emoji and no per-item estimate or date; sub-bullets (3 spaces) only for `❓ Who: question`, `✅ confirmed fact`, `🔒 blocker`; floating dates are a `🔒` bullet at the top; versions plain ("v4", not "v4.0.0"). Dates and estimates stay in the plan or Jira fields, not in the description.

## Steps
1. Source: read the table or proposal file the owner points to. List what will be created (count, titles, parent) before writing.
2. Model: when the owner names a model ticket, read it with `getJiraIssue` (`fields: ["*all"]`) to copy shape (type, assignee, parent, estimate, dates, labels).
3. Metadata, once per issue type: `getJiraIssueTypeMetaWithFields` with `requiredFieldsOnly: false`. Do not assume fields exist:
   - Subtask types in simplified projects often have NO dates, estimate or priority. Then keep dates and estimates out of the description (see description format) and put only blockers there.
   - Start date is a custom field (e.g. `customfield_10014`); due date is `duedate`; estimate is `timetracking: {"originalEstimate": "65d"}`. Pass them through `additional_fields`.
   - A Subtask needs a non-epic parent (Task or Story). An epic cannot hold subtasks directly: create a Task under the epic and the subtasks under that Task.
4. Parent first (alone), keep its key. Then all children in ONE message as parallel `createJiraIssue` calls (`parent: KEY`). Order of keys follows the call order.
5. Edits: `editJiraIssue` per issue, parallel. Read first when the new value depends on the old one.
6. Verify cheaply: one `searchJiraIssuesUsingJql` (`parent = KEY`, `fields: ["summary","status"]`) and compare the count with the plan.
7. Report: parent link, list of `KEY - title`, what could not be set (fields missing on the type), and the Atlassian V1 endpoint notice if the server instructions require it.

## Context economy
- Every create response is about 2 KB of JSON that stays in context. For more than about 10 issues, delegate steps 4-6 to a subagent (`implementer`) with the full list and field map, and ask for a compact `KEY - title` list back.
- Pass `contentFormat: "markdown"`. Descriptions with trailing double-space line breaks render fine.

## Learnings log
- 2026-12-01 (ABC, the employer): ABC-7 task plus 21 subtasks created in one parallel call. Subtask type had only summary, description, assignee, labels, parent: dates went into the description. cloudId can be the site host `your-site.atlassian.net`. Worklogs are the owner's, never added by the agent.
