---
name: explain
description: Explain a code change or how something works to the human operator in plain business language, as named UCE sections with Mermaid diagrams. Use on /explain or when the owner asks to explain a diff, commit, PR, plan or module ("wyjaśnij zmianę", "jak to działa", "po co ta zmiana"). For the human reader, not for agents. Not for tiny edits the owner already understands.
---

# 🧑‍🏫 Explain (for the operator, less reading)

Goal: the owner understands a change or a mechanism fast, without knowing the domain or reading the diff.
Reader = a strong programmer who does NOT know this domain. Never assume domain terms; define one in a few words the first time it appears.

## Input
- Change: `git diff`, a commit, a PR, a plan, or "what I just did". Read it yourself (large diffs: `scout` subagent, then explain from its facts; check key claims in the source).
- Not a change: a module, flow or feature ("how does X work").
- Unknown intent behind the change: look in commit message, ledger, SPEC.md, task text. Still unknown: say "reason not stated, my inference is ..." and mark it as inference.

## Output: six named sections, in this order
Each section is a heading with an emoji and one word, then UCE lines (`defaults/STYLE.md`: one thought per line, emoji first, plain words, no ids, hashes, line numbers or file paths unless the owner asks).
Skip a section only when it is empty, and say so in one line.

1. **🔄 Co** - what changed; or, when it is not a change, how it works.  
   Business view first: what the user or the business sees differently.  
   No domain knowledge assumed.
2. **🎯 Po co** - why.  
   Business reason, or technical reason, whichever fits the change (say which).  
   What hurt before, what is true afterwards.
3. **⚖️ Decyzje** - decisions already made (with the reason) and decisions still open (with a recommendation).
4. **🛠️ Jak** - how it is done technically, in the simplest terms.  
   Name the idea first, then the parts.  
   Real names only where the owner must find them later.
5. **💡 Przykład** - one small concrete example in plain language (input, what happens, result).  
   Skip only when the change is purely mechanical.
6. **⚠️ Ryzyka** - trade-offs and risks: what we gave up, what can break, what is not covered, how to notice.

Section headings stay in Polish (owner language); change them if `local/profile.md` sets another language.

## Mermaid diagrams
- Use them where a picture explains faster than lines: change (before/after), technical flow, business flow, states.
- Put each diagram inside the section it explains, with one line saying what to look at.
- Choose the type by the question:
  - what happens in what order -> `flowchart` or `sequenceDiagram`,
  - what states and moves between them -> `stateDiagram-v2`,
  - how parts relate -> `flowchart` (keep to about 8 nodes),
  - before vs after -> two small flowcharts or one with the changed nodes marked.
- Business flows use business words in nodes, technical flows may use names.
- No diagram when it only repeats the text. Never a diagram of more than about 10 nodes: split it.
- Plain Mermaid syntax only (renders in GitHub, Obsidian, the desktop app). Quote labels with special characters.

## Wording (hard)
- Telegraphic: subject, verb, thing. A line is a fact, not a sentence of argument.
- No connectors ("ponieważ", "dlatego", "więc", "natomiast", "ale też"), no filler, no hedging.
- No adjectives or adverbs unless they carry a fact (a size, a state, a limit). Cut "jasny", "prosty", "ważny", "głównie", "dokładnie".
- Structure: a bullet = one mental "and this" (one point).
  Details of a point = soft line breaks inside the same bullet (line end with two spaces), never sub-bullets.
  A clarification of one thought = short parentheses on that line.
- Enumerations: every item on its own line (soft break), never a comma list inside one line (two or more items).
  An enumeration inside a point stays inside that bullet; it does not become separate bullets.
  Bad: "Delegacja: Luna (proste), Terra (implementacja), Sol (trudne)."
  Good, one bullet:
  "- 🔄 Delegacja po poziomach:" then soft-break lines "Luna: proste." / "Terra: implementacja." / "Sol: trudne, przegląd."
- No intro or closing line, no restating the heading.
- Each line at most about 10 words; cut and re-read once before sending.
- Bad: "Powód jest techniczny i kosztowy, ponieważ wysoki model siedział w głównej sesji."
  Good: "Drogi model siedział w głównej sesji. Teraz tylko w trudnych zadaniach."

## Rules
- Facts from the change, not from names: check the code before claiming what it does. Mark inference as inference.
- Separate what changed from what you think about it (risks are your assessment, say so).
- Short beats complete. The owner can ask for more detail per section.
- Do not paste the diff. Do not retell every file; group by meaning.
- Report in the UCE profile. Subagents that write to the owner get the profile too.
