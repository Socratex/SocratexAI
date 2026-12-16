---
name: status-map
description: Build or update a STATUS-MAP.md, a Mermaid mindmap of project status growing from the centre outwards (phases, tasks, subtasks, what is done, open, blocked and by whom). Use on /status-map or when the owner asks for a status tree ("mapa statusu", "drzewko statusu", "co zrobione, co blokuje"). Whole project or one feature. Not for PLAN, SPEC or README (those stay normal text).
---

# 🌳 Status map

Goal: the owner sees in one picture what is done, what is open and what blocks what.
PLAN, SPEC, README stay normal documents. The status lives only in `STATUS-MAP.md`.

## Where the file goes
- Source of truth: `STATUS-MAP.md` (agents edit it). Zoomable view: `STATUS-MAP.html`, generated, never edited by hand.
- After every change of the map run `python3 modules/tools/scripts/status_map_render.py <path>/STATUS-MAP.md` (headless Chrome, offline, writes the .html next to it).
- Next to PLAN.md / SPEC.md in the project docs (for example `mle-backend/STATUS-MAP.md`).
- Whole project: `STATUS-MAP.md`. One feature: `STATUS-MAP-<feature>.md`, the feature is the centre.
- A project with an older `STATUS.md` keeps it. Never overwrite it.

## Input (read, do not invent)
- PLAN, SPEC, parity or gap lists, QUESTIONS, tickets.
- Evidence for state: `git log`, tests, code. A plan checkbox alone is not evidence.
- Plan and git disagree: git wins, add a ⚠️ node.
- Unknown state: ❓ node. Never guess a status.

## File shape
1. Frontmatter: `type: status`, `title`, `description` (scope), `updated` (date).
2. One line of marks legend.
3. One `mindmap` block.
4. Optional table "Blocks": node, waits for, who. Only when the tree is not enough.
5. One line how to update.

## Mindmap rules
- Centre `root((name))` = scope. First level = phases or areas. Deeper = tasks, subtasks.
- Every node starts with a status emoji: ✅ done · ⏳ in progress · 🔒 blocked · ❌ not started · ⚠️ risk · ❓ unknown.
- Blocker lives inside the blocked node (no child nodes for blockers): `⛓️ decision <who> - what is needed` when a person must decide, or `⛓️ blocked by node <name> - why` when another node blocks it. A blocked node gets the 🔒 status.
- A parent shows ✅ only when all children are ✅. Otherwise ⏳.
- Doable now: a node that is not ✅, has no blocker of its own and no unfinished blocking node gets the badge `▶️` before the status and a line `:::ready` directly under it (same indent, its own line; never on the node line). The init line carries the CSS that draws a bright yellow frame, fill stays. Only real tasks, not group parents. When only a part is blocked (for example real calls vs the fake client), the node stays doable and the blocked part is a child node.
- Blocked: every 🔒 node gets a line `:::blocked` directly under it (same rules as `:::ready`), drawn with a red frame.
- Depth at most 4 levels. More: split into a per-feature map.
- Node = `nN["<status><topic emoji> name<br/><br/>what it is<br/><br/>blocker"]`. Name is only the name (no plan numbers, phase numbers or gap numbers). Description: 2-8 words, a fact. Blocker block only when blocked. Unique ids (n1, n2, n7a, ...) Quotes make `( ) [ ] { }` safe. Question ids (K-05) may appear only in the blocker line.
- First line of the block: `%%{init: {"themeCSS": ".ready rect, .ready path, .ready polygon {stroke:#ffe600 !important; stroke-width:4px !important;} .blocked rect, .blocked path, .blocked polygon {stroke:#ff1744 !important; stroke-width:4px !important;}", "mindmap": {"padding": 28, "maxNodeWidth": 240}}}%%` (frame of doable nodes, spacing between nodes).
- Indent with spaces, one level = 2 spaces. Plain Mermaid only.

## Update
- Edit the changed nodes and `updated`. Do not rewrite the whole tree.
- A finished task flips its node, adds nothing else.
- Finish every task that changes a phase, task or blocker with a map update and a re-render of the .html.
- Reply to the owner per `defaults/STYLE.md`: one result line, what flipped, one ❓ if a decision is open.
