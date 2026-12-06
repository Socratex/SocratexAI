---
type: rule
title: Agent memory format and location
description: Where agent memory lives per project, and how it is written (telegraphic, important only, compacted). Applies to every project and every agent.
updated: 2026-12-06
---

# 🧠 Agent memory

Memory is loaded at the start of every session, so every character is paid again each turn. Write it as a telegram.

## 📍 Location (per project)
- Storage `repo`: `<repo>/.socratex-ai/memory/`
- Storage `local`: `$SOCRATEX_HOME/local/projects/<key>/memory/`
- The project's storage mode decides (same resolver as `self_audit.py`: `core/knowledge.py`, `data_dir_quiet`). Never both.
- Claude Code reads it through the `autoMemoryDirectory` setting. Setting it is a configuration change: backup first (`modules/tools/scripts/backup.py`) and the owner's explicit yes.
- Until it is set, the default folder is used and the same format rules still apply.
- A fact true for every project (owner, tools, language) goes to `local/profile.md`, not to a project memory.

## ✍️ Format
- Index `MEMORY.md`: one line per memory, at most about 80 characters: `- [Title](file.md) — hook`. The whole index stays small (loaded at start; Claude Code cuts it after 200 lines or 25 KB).
- Memory file: frontmatter `name`, `description` (a few words), `metadata.type`. Body: the fact in one or two telegraphic lines. No story, no date of the conversation, no "owner was annoyed".
- Add `Why:` / `How to apply:` only when the reason is not obvious from the fact, one short line each.
- Telegraphic = subject, verb, thing. No filler, no hedging. Facts you can read from code, git or INDEX.json are not memory.
- Link related memories with `[[name]]` only when the link helps; never link to a memory that does not exist.

## 🧹 Compaction
- Before adding: search the index. Same fact, other words: update the old file, do not add a second.
- Fact stale or wrong: delete it. Fact now covered by a rule document or `local/profile.md`: move it there, delete the memory.
- Index over about 40 lines or a file over about 10 lines: compact it (merge, shorten, drop what the model works out itself). Run `memory-review` for the monthly pass; `self-audit` logic (backup of removed lines with counters) applies to rule files.

## 🚫 Never
- No secrets, tokens, client names under NDA, or personal data beyond what the owner already put in `local/profile.md`.
- No second copy of a rule that lives in a rule document.
