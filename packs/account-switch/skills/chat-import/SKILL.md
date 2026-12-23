---
name: chat-import
description: Importuje czaty Claude wyeksportowane przez export_transcript (session-export-*.zip z Downloads) do tego konta, żeby pojawiły się w sidebarze i dało się je wznowić. Użyj gdy user chce zaimportować/przywrócić/przenieść czaty z innego konta.
---

# chat-import

Odwrotność eksportu (`export_transcript` zapisuje zipy do `~/Downloads`).
Zip zawiera `transcript.jsonl`, `metadata.json`, `local-session-state.json`, opcjonalnie `<id>/custom-title.json` i `<id>/tool-results/`.

## Kroki

1. Zrób suchy przebieg i pokaż userowi listę (tytuł, cwd, rozmiar, czy już istnieje):
   `python3 $SOCRATEX_HOME/packs/account-switch/skills/chat-import/import_sessions.py --dry-run`
   Domyślnie bierze wszystkie `~/Downloads/session-export-*.zip`.
   Konkretne zipy: podać ścieżki jako argumenty.
2. Po zgodzie usera uruchom bez `--dry-run`.
3. Powiedz userowi, żeby zrestartował aplikację desktop, jeśli czatów nie widać w sidebarze.

## Co robi skrypt

- Transkrypt idzie do `~/.claude/projects/<cwd z / i . zamienionymi na ->/<cliSessionId>.jsonl`.
- Pliki dodatkowe (custom-title, tool-results) idą do `<cliSessionId>/` obok.
- Rekord sidebaru `local_<id>.json` powstaje w katalogu konta, które było ostatnio aktywne w `~/.config/Claude/claude-code-sessions/`.
  Flagi `adoptedFromOtherSurface` i `fromCliTranscript` ustawione jak przy adopcji z CLI.
- `<home>` w metadanych jest podmieniane na `$HOME`.
- Istniejących czatów (ten sam `cliSessionId`) nie nadpisuje, pomija.

## Zasady

- Pisać po polsku, krótko.
- Nigdy nie nadpisywać istniejących plików.
- Brak obsługi uprawnień i stanu runtime (`isRunning` itp.), importowane czaty są "martwe" do wznowienia.
- Linki `claude://.../local_<id>` ze starego konta nie zadziałają, nowe id jest w tabeli wyniku.
