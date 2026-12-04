---
name: diagramize
description: Explain a code change or how something works to the human operator mostly as colored Mermaid diagrams with emoji, one diagram per section, telegraphic UCE lines only as a supplement. Use on /diagramize or when the owner asks for a diagram-first explanation ("zdiagramuj", "pokaż na diagramach", "wyjaśnij obrazkowo"). Visual twin of explain. For the human reader, not for agents.
---

# 🗺️ Diagramize (explain, but as pictures)

Same goal and input as `explain` (read `skills/explain/SKILL.md` for Input and Rules; they apply unchanged).
Difference: the content lives in diagrams. Text only supplements.
Reader = a strong programmer who does NOT know this domain. Define a domain term in a few words in the node where it first appears.

## Output: six sections, same names and order as explain
Each section = heading (emoji + one Polish word) + exactly one diagram + 1-3 UCE lines under it.
Section never has text without a diagram. If a section is empty, say so in one line and skip it.

1. **🔄 Co** - `flowchart`: what changed (before -> after), or how it works. Changed nodes get the status color.
2. **🎯 Po co** - `flowchart LR`: pain before -> cause -> state after.
3. **⚖️ Decyzje** - `flowchart`: one node per decision. Made = `done` color with the reason in the node. Open = `open` color with the recommended option marked 💡.
4. **🛠️ Jak** - `flowchart` or `stateDiagram-v2`: parts and their order. Real names only where the owner must find them later.
5. **💡 Przykład** - `sequenceDiagram`: one concrete case, input -> steps -> result. Skip only when the change is purely mechanical.
6. **⚠️ Ryzyka** - `flowchart`: risk -> effect -> how to notice. Risk nodes use the `risk` color.

## Diagram rules
- Content goes into nodes and edge labels. Every node starts with an emoji (legend below).
- Node text: 2-6 words, a fact. No sentences.
- At most about 8 nodes per diagram. More: cut detail, do not add a second diagram.
- One diagram per section. Never two.
- Plain Mermaid only (GitHub, Obsidian, desktop app). Quote labels with special characters.
- No diagram that only repeats the lines under it. The lines add what a picture cannot: a reason, a limit, a number.

## Color palette (fixed meaning, same in every diagram)
Put this block at the end of every diagram that uses colors, and apply with `class`:

```
classDef new fill:#d4f8d4,stroke:#2e8b2e,color:#000
classDef changed fill:#fff3bf,stroke:#b08900,color:#000
classDef risk fill:#ffd6d6,stroke:#c0392b,color:#000
classDef same fill:#dbe9ff,stroke:#2f6fb5,color:#000
classDef out fill:#eeeeee,stroke:#888888,color:#555
classDef done fill:#e3d9ff,stroke:#6a4bc4,color:#000
classDef open fill:#ffe4c7,stroke:#d9730d,color:#000
```

Meaning:
- new (green): added, works.
- changed (yellow): modified.
- risk (red): can break, removed, lost.
- same (blue): untouched, context.
- out (grey): out of scope.
- done (violet): decision made.
- open (orange): decision open.

Emoji legend for nodes: ➕ new · ✏️ changed · ⚠️ risk · 🗑️ removed · 👤 user or owner · ⚙️ system step · 💾 data · 🌐 outside service · ❓ open question · 💡 recommendation.

## Lines under the diagram (hard)
- 1-3 lines, UCE (`defaults/STYLE.md`): emoji first, one thought per line, telegraphic.
- No connectors, no filler, no hedging, at most about 10 words per line.
- Enumerations: one item per line (soft break), never a comma list.
- No ids, hashes, line numbers or file paths unless the owner asks.
- First line of the whole reply: one-line result with an emoji. Last: the one decision question, if any, marked ❓.
- A color legend is not repeated in text; the palette is fixed and known.

## Rules
- Facts from the code, not from names. Mark inference as inference (node color `open` or a ❓ node).
- Do not paste the diff. Group by meaning.
- Short beats complete. The owner can ask for more detail per section.
- Subagents that write to the owner get the UCE profile and this palette.
