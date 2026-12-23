---
name: account-switch
description: Move Claude chats to another account. Use when the owner switches accounts and wants to save active chats on the old one or load them on the new one.
---

# account-switch

Two steps: `save` on the old account, `load` on the new one. "Chats" are the Claude sessions in the sidebar.
No step given and it is not clear from the owner's words: ask which one. Reply in the owner's language, briefly.

## save (old account)
1. Load the tools: `ToolSearch select:mcp__ccd_session_mgmt__list_sessions,mcp__ccd_session_mgmt__get_session,mcp__ccd_session_mgmt__export_transcript`.
2. `list_sessions` with `include_archived: false`, `limit: 100`. All projects, unless the owner names one (filter by `cwd`; `group` can be null).
   The tool leaves out the current session: add it with `get_session self` if the owner wants it.
3. Per chat: title, last activity, branch or PR, ticket (only if in the title or branch), `link`. A missing field stays empty.
4. Write `<SOCRATEX_HOME>/local/handovers/ACTIVE-CHATS.md`: date, a table with these fields, then "Gaps": what could not be found.
5. Show the list and ask which chats to export. `export_transcript` writes a zip to Downloads (limit 6 per hour). Never export in bulk without asking.

## load (new account)
1. Dry run, then show the owner the list (title, cwd, size, whether it exists already):
   `python <SOCRATEX_HOME>/packs/account-switch/skills/account-switch/import_sessions.py --dry-run`
   It takes every `session-export-*.zip` in Downloads. Pass zip paths to take only those.
2. After the owner's yes, run it without `--dry-run`.
3. Chats not in the sidebar: ask the owner to restart the desktop app.

## Rules
- Only metadata is read while saving, not the chat text.
- Loading never overwrites: a chat with the same `cliSessionId` is skipped.
- Old `claude://` links do not work on the new account. New ids are in the script output.
- Never archive or delete chats without a clear request.
