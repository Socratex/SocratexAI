---
name: create-advisor
description: Create a new advisor variant, a helper that predicts how one person or role would decide, from their written principles. Use on /create-advisor, "create advisor", "new advisor", "stwórz doradcę", "nowy advisor". Not for switching an existing advisor on (use /sox configure).
---

# Create an advisor

Goal: a new folder `modules/profiles/advisor/<name>/` that the `advisor` profile offers as a variant.
Format and tools: `modules/profiles/advisor/setup/README.md`; a filled example: `modules/profiles/advisor/SocratexDev/`.

## Steps
1. **Ask once** (one form, recommendation first):
   - name (folder name, no spaces; `setup` is taken),
   - whose decisions it predicts and in which area,
   - where the principles come from (the person says them now, documents, or session archives).
2. **Folder**: copy `setup/templates/*.json` into `modules/profiles/advisor/<name>/`.
3. **README.md** with frontmatter. `description` is one plain sentence on what this advisor does: the configurator shows it as the tooltip of the variant.
4. **Principles** into `PRINCIPLES.json`:
   - only what the source really says, never invented,
   - `status: candidate` until the person confirms it (two or more pieces of evidence make it `active`),
   - habits that should not be copied blindly go to `BIASES.json`.
5. **Raw data** (chats, decisions, exports) goes to `local/advisor/<name>/data/`, never into `modules/` or git. Personal principles of a third person: ask whether the folder may be committed at all.
6. **Review**: show the principles in UCE, apply the person's corrections.
7. **Check**: `INDEX.json` in the new folder lists its files; `/sox configure` shows the new variant under advisor.

## Limits
- The advisor predicts and explains; it never decides or acts (`setup/AGENT.md`).
- No claim of accuracy without a blind test (`setup/README.md`, pipeline).
