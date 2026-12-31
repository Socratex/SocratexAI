---
type: template
title: Knowledge note
description: Frontmatter and layout for any rule document, guide or knowledge note, so scripts can index it and agents can skim it.
updated: 2026-12-30
---

# 🗂️ Knowledge note template

One file is one concept (a rule set, a guide, a table, a runbook, a design). The path is its identity. Folders may carry an `index.md` or an `INDEX.json` entry for progressive disclosure; link related notes with plain relative Markdown links.

```markdown
---
type: <rules|guide|design|reference|log|runbook|template>
title: <short title>
description: <one line: what it is and when to read it>
updated: <YYYY-MM-DD>
tags: [optional, tags]
---

# <emoji> <title>

<body: free-form Markdown, the most important point first>
```

- `type`, `title` and `description` are required; `modules/tools/scripts/build_index.py` reads them to refresh `INDEX.json` (it never removes entries by hand-written keys).
- Data that scripts consume stays in JSON; this format is for text that people and models read.
- Every section heading starts with an emoji, unless the target format or the project forbids it.
- Change history belongs in git; a long-lived knowledge folder may add a `log.md` with dated one-line entries.

## 📏 Rules for agents (rule documents, CLAUDE.md, AGENTS.md, preferences)

- Lists, not prose: one rule per bullet, one or two short sentences.
- Say what to do; add the reason only when it decides edge cases.
- One home per rule: update the existing one, link to it, never copy it.
- No generic advice a strong model follows anyway.
- No limits that a script, linter or hook already enforces.
- Rewrite old prose into lists when you touch that rule, not in bulk.
