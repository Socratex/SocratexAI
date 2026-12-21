---
type: pack
title: bugsink
description: Read and triage errors in a Bugsink (Sentry-compatible) tracker via REST API or UI; read-only by default
updated: 2026-12-19
---

# bugsink

Read and triage errors in a Bugsink (Sentry-compatible) tracker via REST API or UI; read-only by default.

- When: Owner asks to check, list, triage or analyse Bugsink or Sentry-DSN errors, or to find events behind a request_id.
- Default on this machine: enabled (installed).


Install: `sox pack install bugsink --yes` (symlinks into `~/.claude/skills`, backup first, needs the owner's yes). Plan only without `--yes`.
Remove: `sox pack remove bugsink --yes` (removes only the symlinks; the skill stays in the pack).
