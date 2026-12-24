---
name: docs-detect
description: Find the documentation of a project (README, CLAUDE.md, docs/, wiki, ADRs, runbooks) and propose it for the Docs list in the configurator. Use on /sox docs-detect.
---

# 🗂️ Detect project documentation

🎯 Result: `docs.proposal.json` in the project data folder. The owner approves entries in the configurator (Project > Docs). You never edit `docs.json` and never write anything else.

## Steps
1. Find the repo folder (the project root of this session) and read the entries the owner already has: `python $SOCRATEX_HOME/core/sox context --project <repo>` names the project; the configurator list is `docs.json` (read only, never edit).
2. Look for documents a person would open to understand or operate the project: README, CLAUDE.md, `docs/`, `doc/`, `wiki/`, ADRs, runbooks, API descriptions in Markdown, deploy or onboarding guides. Use `rg --files -g '*.md'`; skip `node_modules`, `vendor`, `logs`, hidden folders, generated files and files over 200 KB. Markdown only.
3. Read the first screen of each candidate. Per entry decide:
   - `path`: repo-relative, no `..`, no absolute path. A glob (`docs/api/**/*.md`) when a folder is one topic or has over 20 files.
   - `title`: the row name, at most 3-4 words, one fitting emoji first, in the style of the rule titles in the configurator (`🚀 Deployment modes`, `🐳 Docker practices`, `🗄️ Audit log storage`). Never the file name, the raw first line or frontmatter text; shorten long document titles.
   - `description`: the tooltip of the row, 1-2 short sentences: what the document is and when to open it (`Full guide to the dev and prod docker compose setup. Open before touching deployment.`).
   - `level`: `on-demand` (default) or `off` for a document that is noise (changelog dump, meeting notes).
   - `reason`: one line, why it belongs in the list.
4. Write the entries as `{"entries": [...]}` to a JSON file in the scratchpad, then run:
   `python $SOCRATEX_HOME/modules/tools/scripts/docs_proposal.py --project <repo> --entries <file>`
   The script checks every path and writes `docs.proposal.json`. Fix what it refuses and run again.
5. Tell the owner: how many entries, and that they approve them in the configurator (Project > Docs), then reload. Offer `/sox configure`.

## Rules
- Never level `always`: a document is too large for every session; only a pointer line reaches the rules.
- Include documents that are already on the list too: approving overwrites their title and description with yours (the owner's level stays). Always give every entry a fresh short name, emoji and tooltip text.
- Do not list `AGENTS.md` or `INDEX.json` (the configurator shows them as rules already).
- Do not invent documents; every path must exist.
