---
type: pack
title: gpt-share-read
description: Read a public ChatGPT share link (chatgpt.com/share/...) or a saved HTML of it into Markdown or JSON; also search local ChatGPT exports (gpt
updated: 2026-12-19
---

# gpt-share-read

Read a public ChatGPT share link (chatgpt.com/share/...) or a saved HTML of it into Markdown or JSON; also search local ChatGPT exports (gpt/gpt_conversation_archive.py).

- When: Owner pastes a chatgpt.com/share link or asks to search an exported ChatGPT archive.
- Default on this machine: disabled (not linked anywhere).
- Tools live in `gpt/` inside the pack. Do not use WebFetch or a browser for these links.

Install: `sox pack install gpt-share-read --yes` (symlinks into `~/.claude/skills`, backup first, needs the owner's yes). Plan only without `--yes`.
Remove: `sox pack remove gpt-share-read --yes` (removes only the symlinks; the skill stays in the pack).
