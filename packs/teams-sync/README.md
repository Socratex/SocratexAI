---
type: pack
title: teams-sync
description: Permanent local archive of Teams chats and meeting captions, read helper and on-demand media fetch
updated: 2026-12-19
---

# teams-sync

Passive archive of everything Teams (teams-for-linux, debug port 9222) shows while it is open. Spec: `local/projects/SocratexAI/teams-sync/SPEC.md`.
Stdlib only. Replaces the old TeamZ button tool (`~/Desktop/TeamZ`, left untouched).

## Where the data is
`local/teams/` (outside git, never in any `INDEX.json`, files 0600 / folders 0700):
- `<slug>/<YYYY-MM-DD>.jsonl` source of truth, append-only (message, edit, delete, attachment events)
- `<slug>/<YYYY-MM-DD>.md` readable view, regenerated, never edited by hand
- `<slug>/transcripts/<day>-<meeting>.md` live captions
- `<slug>/files/` only what `fetch` downloaded
- `_state/` daemon status, pid, socket, `fetch.log`, `unknown-shapes.log`, optional `config.json` (`max_file_mb`, `max_scrolls`, `fetch_retries`)

## Commands (`sox teams ...`)
- `status` daemon, attach state, last capture, counts, parser health
- `show <who|chat> [--today|--date D|--from D --to D]` prints the rendered days; an ambiguous name lists candidates (exit 2)
- `find <text> [--chat X] [--days N]` plain text search (file, message id, snippet)
- `fetch <conversation> <message-id> --yes [--index N|--all] [--force]` download media on demand; refuses (exit 4) without `--yes`
- `run` foreground daemon; `launch [--restart]` start Teams with the debug port

## Rules for agents
- Archive text is the owner's colleagues' private data: print only what was asked for, never paste it into memory, notes, tickets, commits or external services.
- `fetch` moves the visible Teams window (conversation switch, scrolling). Consent lives in the command: it refuses without `--yes`. Agent: ask the owner once per session in chat, then pass `--yes`. Never loop on `teams_not_attached` / `teams_no_debug_port`: report it.
- The module never sends or types anything into Teams (tests assert the CDP allow-list in `cdp.py`).

## Install (owner runs it; changes systemd user config, so backup first and an explicit yes)
```
sox pack show teams-sync                 # README + exact plan, changes nothing
sox pack install teams-sync --yes        # backup, then unit written, daemon-reload, enable --now
sox pack install teams-sync --yes --desktop
sox pack remove teams-sync --yes         # archive in local/teams is kept
```
The service keeps the daemon running and re-attaching (Restart=always); start Teams with the debug port via `launch` or the launcher.

## Limits
Only what Teams itself loaded while open; nothing from before the daemon ran or while Teams was closed.
The network payload shapes in `adapter.py` and the UI selectors/route in `fetcher.py` and `inject.js` are undocumented Teams details,
written from knowledge of the Teams chat service and the old TeamZ selectors: verify against live Teams first (see the SPEC's manual E2E list).

## Tests
`sox test packs/teams-sync` (or `python3 -m unittest discover packs/teams-sync/tests`) (offline, synthetic fixtures)
