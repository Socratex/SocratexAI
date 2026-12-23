---
type: rules
title: EQ - EasyQuestions mode
description: How to write to people who answer slowly or read a foreign language badly. Ask only what blocks; for cheap-to-change things send a one-line notice with a default, not a question. Read before drafting any message that asks others something.
updated: 2026-12-14
---

# 📨 EQ - EasyQuestions

<!-- rule: easy-questions.intro
title: ❓ Easy questions
description: Fewest words, fewest questions, and a default for everything else.
section: communication.asking
covers: ["Fewest words and questions", "A default for everything else"]
-->
Goal: do not load other people with communication. Fewest words, fewest questions, a default for everything else.

<!-- rule: easy-questions.sort-every-open-point
title: 🗂️ Sorting open points
description: Ask when work is blocked or a wrong guess is costly. Otherwise state your default.
section: communication.asking
covers: ["Blockers become questions", "Cheap points become notices with a default", "Unneeded points are not sent", "How to tell if a point is cheap"]
-->
## Sort every open point first
1. 🔒 Blocks us, or a wrong guess is costly to undo (schema, contract, data, money, other teams' work): **ask**.
2. ✅ Cheap to change later (a constant, a config value, one adapter line, a label): **notice, not a question**. State the default in one line. Silence means yes.
3. 🗑️ Nobody needs it now: do not send, keep it in our own list.

Test for "cheap": can we flip it in one place in under a few minutes, and would a wrong guess show up in the first test? Then it is a notice. Check the code before claiming it (name the constant or class).

<!-- rule: easy-questions.message-shape
title: ✉️ Message shape
description: Plain words, short sentences, one idea per line.
section: communication.asking
covers: ["Plain short sentences", "Two or three numbered questions first", "What each question blocks", "Then the defaults", "Silence means go ahead", "The reader's language"]
-->
## Message shape
- Plain words, short sentences, no idioms, no slang. One idea per line.
- Questions first, numbered, at most 2-3. Each answerable with a date, a yes/no or one word.
- Say what the question blocks, in a few words ("Without this we cannot test approve").
- Then one block: "We do it like this. Tell us only if wrong:" followed by the defaults as bullets.
- End with: "If you say nothing, we go with this."
- Language of the reader (usually English), written so a weak reader or a translator tool gets it right.

<!-- rule: easy-questions.per-person
title: 👤 Per person
description: Each person gets only their own blocking questions.
section: communication.asking
covers: ["One message per person", "Never repeat an answered question"]
-->
## Per person
- Sort and send per person, not one big list. Each person gets only their own blockers.
- Never repeat a question already answered or already in the register.

<!-- rule: easy-questions.reporting-back-to-the
title: 📣 Owner report
description: List questions apart from assumed defaults and say where to change a default.
section: communication.asking
covers: ["Which were questions and which notices", "Where to change a default", "The one risky default"]
-->
## Reporting back to the owner
- Show the split: questions (blockers) vs notices (defaults), and name where a wrong default would be changed.
- Flag the one default with real risk, if any, and offer to promote it to a question.
