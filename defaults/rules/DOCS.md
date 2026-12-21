---
type: rules
title: What goes into project documentation
description: Docs hold formats, statuses, business data, specs, plans and decisions; never mirrors of code or git state such as branch names, paths or line positions.
updated: 2026-12-16
---

# 📝 What goes into project documentation

<!-- rule: docs.intro -->
Docs describe the project, not the repository. Code and git already record where things are; a copy in a doc goes stale and misleads.

<!-- rule: docs.write -->
## ✅ Write
- Formats and conventions (for example the shape of a release branch and tag).
- Statuses, phases, blockers, end dates.
- Business rules and data, specs, plans, decisions and their reasons.
- Open questions with a default.

<!-- rule: docs.never-write -->
## ❌ Never write
- A mirror of the code: which file, path or line holds what.
- Concrete branch names, tags, commit ids or "branch X exists / tag Y is set".
- Lists of classes or folders that the code tree already shows.

<!-- rule: docs.where-a-format-goes -->
## 📍 Where a format goes
- A technical convention (branch format, naming, commands) goes only to the technical doc (README-TECH). Other docs point to it.

Origin: owner, 2026-12-16, after a release branch name was written into status docs.
