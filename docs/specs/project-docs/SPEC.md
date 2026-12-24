---
type: spec
title: Project documentation list in the configurator
description: A per-project docs.json says what counts as documentation; the configurator scans, edits and shows it, and the agent can propose entries
updated: 2026-12-24
---

# Project documentation list

## Goal
The configurator shows the documentation of a project (README, CLAUDE.md, `docs/**`) in the Project > Docs sub-section.
What counts as documentation is kept in one file, `docs.json`, so the owner can correct it and the agent can propose additions.
Today Docs lists only rule blocks of the repo's `AGENTS.md` and `INDEX.json`; a repo with a large `docs/` folder shows "none".

## Out of scope
- Loading the full text of a document into context (level `always`). Only pointers go to the compiled rules.
- Reading or indexing document content. The list holds paths, titles and descriptions only.
- Calling an AI from the configurator. The configurator never calls a model.
- Documents outside the project repo (Confluence, Drive, superplan).
- Moving existing rule blocks (`project-repo` layer) into the new list.

## Decisions
1. **File**: `docs.json` in the project data folder, next to `project.json`. It follows the project's storage mode (local or repo). Reason: one place for project settings; the agent guard blocks agent edits there, so only the configurator (an owner action) writes it.
2. **Entry**: `{"path": "docs/devops.md", "title": "...", "description": "...", "level": "on-demand|off", "source": "scan|ai|manual"}`. A `path` may be a glob (`docs/**/*.md`); a glob entry counts as one row with a file count. Reason: a big folder stays one switch.
3. **Level**: `on-demand` (default) or `off`. Never `always`. Reason: documents are large; a pointer costs a line, a body costs thousands of tokens.
4. **Context**: each `on-demand` entry becomes one line in the compiled project rules: path, description, "read when ...". The agent reads the file itself when needed. `off` entries are not compiled.
5. **Scan (no AI)**: finds `README*`, `CLAUDE.md` and `**/*.md` under `docs/`, `doc/`, `wiki/`. It skips `node_modules`, `vendor`, `logs`, hidden folders, generated files and files over 200 KB. The first line of a file gives the default title.
6. **Detect with AI**: action `/sox docs-detect`. The agent reads the repo and writes a proposal file (`docs.proposal.json`) with title, one-line description, suggested level and a reason per entry. The configurator shows the proposal for approval; approving merges it into `docs.json` with `source: ai`. The agent never edits `docs.json` itself.
7. **Configurator**: Docs shows one row per entry: title, path, level switch, 📂 open, note. Buttons: Scan, Add, Remove, Edit title and description, Detect with AI (explains the `/sox docs-detect` step). A new scan result is a proposal, not an automatic change.
8. **Not read twice**: a document already shown as a rule row (marker blocks of `AGENTS.md`, `INDEX.json`) is not listed again in Docs.

## Acceptance criteria
1. A project without `docs.json` shows Docs with a "Scan" button and the text "No documentation list yet".
2. Scan on a repo with a large `docs/` folder proposes its `README.md`, `CLAUDE.md` and the files of `docs/` and nothing under `node_modules`, `vendor` or `logs`.
3. Approving a scan writes `docs.json` (valid JSON, schema-checked) and Docs shows one row per entry.
4. Switching a row to `off` removes its line from the compiled project rules; `on-demand` puts it back. The compiled file stays unchanged for other rows.
5. Editing title or description in the page persists after reload.
6. 📂 on a row opens the file or its folder; the page sends only the entry key, never a path.
7. `/sox docs-detect` writes `docs.proposal.json` and nothing else; the configurator lists its entries as pending and approving one adds it with `source: ai`.
8. A path that leaves the repo (`..`, absolute, symlink out) is refused when saving and when opening.
9. With storage mode `repo` the file is written to the repo data folder; with `local` to `local/projects/<key>/`.
10. Existing projects without the file behave as before (no new rule line, no error).

## Edge cases
- Entry points to a missing file: row shows "missing", no compiled line, no error.
- A glob matches nothing: row shows "0 files".
- Two entries cover the same file: the more specific path wins; the file is listed once.
- `docs.json` is invalid JSON: the page shows a banner with the problem and a read-only list; nothing is overwritten.
- A very large `docs/` folder (over 500 files): scan proposes folders as globs, not single files.
- Proposal file is stale (the repo changed): approving skips entries whose path is gone and says so.
- Two configurator sessions write at once: the later save wins only if the file did not change since it was read; otherwise it is refused with a message.

## Verification
- Unit tests: scan rules (includes, excludes, size limit), schema validation, path safety, merge of a proposal, compiled line on and off.
- Configurator API tests next to `tests/test_preset_api.py`: scan, save, open, refuse bad path.
- Manual: configurator on a project with a large `docs/` folder; Docs lists its documentation; toggling a row changes the compiled project rules.
- `sox test` stays green.

## Risks and assumptions
- Assumes the compiled project rules can take a generated block from data (the `compile` step already reads project data); to be confirmed in the first implementation step.
- The AI proposal may miss or over-include documents; mitigated by approval before anything is saved.
- Assumption: only Markdown counts as documentation in v1. Other formats (PDF, OpenAPI JSON) are added to the list by hand.
- Phases: (1) schema, scan, save, compile line; (2) configurator rows and edit; (3) `/sox docs-detect` and proposal approval.
