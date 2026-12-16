---
name: status-map
description: Build or update a STATUS-MAP.md, a Mermaid mindmap of project status growing from the centre outwards (phases, tasks, subtasks, what is done, open, blocked and by whom). Use on /status-map or when the owner asks for a status tree ("mapa statusu", "drzewko statusu", "co zrobione, co blokuje"). Whole project or one feature. Not for PLAN, SPEC or README (those stay normal text).
---

# 🌳 Status map

Goal: the owner sees in one picture what is done, what is open and what blocks what.
PLAN, SPEC, README stay normal documents. The status lives only in `STATUS-MAP.md`.

## Where the file goes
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
- Blocker = child node of the blocked one: `⛓️ waits for Marc BC-8`. This is how "what blocks what" shows (mindmap has no arrows).
- A parent shows ✅ only when all children are ✅. Otherwise ⏳.
2-8 words, a fact. Question ids (K-05) stay, they link to the register.
- Depth at most 4 levels. More: split into a per-feature map.
- Every node is `nN["<status> name<br/>short description"]`: name 2-6 words, description 2-6 words, telegraphic, a fact. Unique ids n1, n2, ... Quotes make `( ) [ ] { }` safe.
- First line of the block: `%%{init: {"mindmap": {"padding": 28, "maxNodeWidth": 230}}}%%` (spacing between nodes).
- Indent with spaces, one level = 2 spaces. Plain Mermaid only.

## Update
- Edit the changed nodes and `updated`. Do not rewrite the whole tree.
- A finished task flips its node, adds nothing else.
- Finish every task that changes a phase, task or blocker with a map update.
- Reply to the owner per `defaults/STYLE.md`: one result line, what flipped, one ❓ if a decision is open.
