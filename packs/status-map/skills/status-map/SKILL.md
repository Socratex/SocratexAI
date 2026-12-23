---
name: status-map
description: Build or update STATUS-MAP.html, an interactive status tree growing from the centre outwards (phases, tasks, subtasks, done, open, blocked and by whom, doable-now nodes framed). Use on /status-map or when the owner asks for a status tree ("mapa statusu", "drzewko statusu", "co zrobione, co blokuje"). Whole project or one feature. Not for PLAN, SPEC or README (those stay normal text).
---

# 🌳 Status map

Goal: the owner sees in one picture what is done, what is open, what can be done now and what blocks what.
PLAN, SPEC, README stay normal documents. Status lives only in `STATUS-MAP.html` (no Markdown twin).

## File
- Next to PLAN.md / SPEC.md in the project docs. Whole project: `STATUS-MAP.html`. One feature: `STATUS-MAP-<feature>.html`, the feature is the centre.
- One self-contained HTML (works offline): the data is JSON in `<script type="application/json" id="map-data">`, the viewer is plain JS (radial layout, pan/zoom, drag, magnetic push-apart, hover brings a node to the front for good, `tighten` pulls nodes closer, `relax` spreads them again, clicking the blue node name in a `blocked by node` line jumps to that node, clicking a node title copies the whole node as text, the filter box hides every node whose text does not contain all typed words, Esc clears it; the status buttons ✅⏳❌🔒▶️ toggle a status filter that combines with the text).
- New map: `python3 modules/tools/scripts/status_map.py FILE.html --new "Title"`, then edit the JSON.
- Update: edit the JSON in the file (Edit tool, small changes only), then run `python3 modules/tools/scripts/status_map.py FILE.html` (validates and re-wraps the data in the current viewer, template `packs/status-map/skills/status-map/template.html`).
- A project with an older `STATUS.md` keeps it. Never overwrite it.

## Data shape
`{"title", "updated", "root": {"emoji","name","desc"}, "nodes": [node]}`
node = `{"s", "e", "name", "desc", "ready", "block", "kids"}`
- `s`: done ✅ · doing ⏳ · todo ❌ · blocked 🔒 · risk ⚠️ · unknown ❓.
- `e`: one topic emoji. `name`: only the name (no plan, phase or gap numbers). `desc`: 2-8 words, a fact.
- `block` (required when `s` is blocked): `{"decision": "Marc", "what": "..."}` when a person must decide, or `{"node": "Other node name", "what": "..."}` when another node blocks it. Question ids (K-05) only in `what`.
- `ready: true`: doable now. Yellow frame and ▶️. Only a real task that is not done, not blocked and has no unfinished blocking node. If only a part is blocked (for example real calls vs the fake client), the node stays ready and the blocked part is a child node.
- Blocked nodes get the red frame automatically from `s: blocked`.

## Input (read, do not invent)
- PLAN, SPEC, parity or gap lists, QUESTIONS, tickets.
- Evidence for state: `git log`, tests, code. A plan checkbox alone is not evidence.
- Plan and git disagree: git wins, add a ⚠️ node.
- Unknown state: ❓ node. Never guess a status.

## Rules
- A parent is `done` only when all children are done. Otherwise `doing`.
- Depth at most 4 levels. More: split into a per-feature map.
- A finished task flips its node and `updated`, nothing else.
- Finish every task that changes a phase, task or blocker with a map update.
- Reply to the owner per `defaults/STYLE.md`: one result line, what flipped, one ❓ if a decision is open.
