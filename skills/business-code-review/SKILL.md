---
name: business-code-review
description: Read-only review of one pull request or branch diff, security first, performance second. Use on "CR", "code review", "review this PR" with a link, number or branch. Draft findings by severity, never posted.
---

# Business code review

Review of ONE pull request or branch diff. Security first, performance second, everything else last.

## Hard rules

- Read-only. Never post, approve, request changes, merge or edit the PR (no `gh pr review|comment|edit`, no write calls to any git host). The owner posts findings himself.
- Findings are a draft: in chat, or in a file in the project's notes folder when long.
- Nothing invented. If the diff does not show it, say "unknown" or ask.
- Review only what the diff changes plus direct callers. Old mess outside the diff is a side note at most.
- Caller claims: text search (`rg`) for the call shapes first; symbol tools are a first pass only.
- Diff over about 150 lines or many files: delegate reading to a cheap subagent that returns findings with `file:line`, not a dump.
- Reply language and style: per the owner's profile (UCE).

## Steps

1. **Intake**: get source and destination branch (or PR number). Fetch locally and diff three-dot (`origin/<dst>...origin/<src>`); `--stat` first, then per file. Hosts without `gh` access: the owner names the branches. Read the ticket (read only) for intent and acceptance criteria when a key is in the branch or title.
2. **Classify the stack** (decides which checks apply): language and framework version, legacy or modern part of the repo.
3. **Security pass (priority 1)**, per changed line:
   - Injection: SQL built from input, dynamic `ORDER BY` or column names, unescaped `LIKE`, shell or `eval`, unsafe deserialization.
   - Authorization: new action or endpoint without a permission check, IDOR (id from request not checked against owner or tenant).
   - Authentication: route outside the auth filter, token or session handling skipped.
   - Input/output: XSS, mass assignment, file paths (traversal), SSRF in outbound calls.
   - Secrets and privacy: keys, tokens, hardcoded production URLs, secrets or personal data in logs or URLs.
   - Money and ledgers: rounding, double posting, missing transaction, race on balance. Always flag; never judge business intent alone.
   - Crypto and transport: weak password hashes, disabled certificate checks, missing CSRF on state-changing actions.
   - Migrations: destructive statements, missing rollback, grants.
4. **Performance pass (priority 2)**:
   - N+1: query or API call inside a loop.
   - Missing limit or pagination, `SELECT *` on big tables, unbounded results in memory.
   - New filters or joins on non-indexed columns (ask for `EXPLAIN`, do not guess indexes).
   - Repeated heavy work per request, synchronous external calls without timeout, transactions held open around slow calls, batch jobs without chunking.
   - A local database may be production: propose read-only `SELECT`/`EXPLAIN` only, as one consolidated script the owner runs.
5. **Everything else (priority 3, short)**: correctness and edge cases (null, empty, wrong type), missing tests for new behaviour, naming or style only when it hurts readability. No nitpick floods.
6. **Verdict**.

## Output

First line: verdict emoji and one phrase. Then, per PR:

```
### <repo>: <PR or branch> <title>

🔴 Blockers (security, data loss)
- file:line, what, why, fix in one line
🟠 Security, should fix
🟡 Performance
🔵 Other (short)
✅ What is fine (only what was actually checked)

❓ Open questions / not verified
```

- Every finding: `file:line`, a concrete failure scenario (input -> wrong result), a severity, and certainty `CONFIRMED` (traced in code) or `PLAUSIBLE` (say what check is missing).
- Name the author of the changed lines (`git blame` on the head; for merge PRs use the original commits, not the merge commit). Findings for someone else's code are said plainly, not dropped.
- Omit empty sections. Max about 15 findings; group the rest as "minor".
- Verdict: `BLOCK` (any 🔴), `FIX BEFORE MERGE` (🟠 present), `OK WITH NOTES`, `OK`.

## Examples of project specifics (optional, from the project's own docs)

Repo-specific stack notes, Jira lookups and where drafts are saved belong in the project notes, not here.

## Not done by this skill

Posting comments, approving or merging, write tests against a database, reviewing code outside the diff.
