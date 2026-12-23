---
type: rules
title: What goes into project documentation
description: Docs hold formats, statuses, business data, specs, plans and decisions; never mirrors of code or git state such as branch names, paths or line positions.
updated: 2026-12-16
---

# 📝 What goes into project documentation

<!-- rule: docs.intro
title: 📚 Docs purpose
description: Do not copy into docs what code and git already record. Copies go stale.
section: workflow.docs
covers: ["Docs describe the project, not the repository", "Copies of code facts go stale"]
-->
Docs describe the project, not the repository. Code and git already record where things are; a copy in a doc goes stale and misleads.

<!-- rule: docs.write
title: ✅ Write
description: Formats, statuses, business rules, specs, decisions and open questions.
section: workflow.docs
covers: ["Formats and conventions", "Statuses, blockers and dates", "Business rules, specs and decisions", "Open questions with a default"]
-->
## ✅ Write
- Formats and conventions (for example the shape of a release branch and tag).
- Statuses, phases, blockers, end dates.
- Business rules and data, specs, plans, decisions and their reasons.
- Open questions with a default.

<!-- rule: docs.never-write
title: ❌ Never write
description: Which file or line holds what, branch names, commit ids, lists of classes.
section: workflow.docs
covers: ["Which file or line holds what", "Branch names, tags and commit ids", "Lists of classes or folders"]
-->
## ❌ Never write
- A mirror of the code: which file, path or line holds what.
- Concrete branch names, tags, commit ids or "branch X exists / tag Y is set".
- Lists of classes or folders that the code tree already shows.

<!-- rule: docs.where-a-format-goes
title: 📍 Format location
description: Branch formats, naming and commands go only into README-TECH. Other docs link to it.
section: workflow.docs
covers: ["Technical conventions only in the technical doc", "Other docs link to it"]
-->
## 📍 Where a format goes
- A technical convention (branch format, naming, commands) goes only to the technical doc (README-TECH). Other docs point to it.

Origin: owner, 2026-12-16, after a release branch name was written into status docs.
