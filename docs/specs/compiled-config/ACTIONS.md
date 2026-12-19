---
type: spec-note
title: Rejestr akcji i skill sox (faza 4)
description: Jak skille SocratexAI stały się akcjami jednego skilla sox, jak działa dopasowanie aliasów, włączanie w projekcie, linie wyzwalaczy i stub CLAUDE.md
updated: 2026-12-19
---

# Rejestr akcji i skill sox

## Co jest gdzie
- `skills/sox/SKILL.md`: jedyny skill SocratexAI w `~/.claude/skills`. Krótki opis, bo płaci się nim w każdej sesji.
- `defaults/actions.json`: ręcznie prowadzona strona rejestru. Aliasy po angielsku i polsku, synonimy, wyzwalacz auto.
- `core/actions.py`: składa indeks ze skilli (`skills/`, `claude/skills/`, `packs/*/skills/`) i z `actions.json`, waliduje, dopasowuje tekst.
- `state/actions-index.json`: wynik `sox actions index` (pochodny, poza gitem).
- Akcja bez skilla (np. `jira-sync`) ma w `actions.json` pole `file` z plikiem instrukcji.

## Komendy
- `sox actions index`: buduje i waliduje indeks. Błąd (skill bez wpisu, zdublowany alias, zarezerwowane słowo) daje kod 1.
- `sox actions list --project <katalog>`: akcje włączone w projekcie.
- `sox actions resolve "<tekst>" --project <katalog>`: wynik dla skilla `sox`.

Kody `resolve`: 0 trafienie albo akcja specjalna (`list`, `configure`), 2 nieznany alias, 3 alias pasuje do dwóch akcji, 4 akcja wyłączona w projekcie, 1 uszkodzone źródła.

## Dopasowanie
1. Tekst bez ukośnika i bez `sox` z przodu, małe litery, bez ogonków (`jirę` = `jire`).
2. Dokładny alias na początku tekstu (id akcji też jest aliasem). Reszta tekstu to argumenty (`jira export PROJ-1` daje argument `PROJ-1`). Wygrywa najdłuższy alias.
3. Gdy brak: synonim gdziekolwiek w tekście.
4. Dwie akcje z tym samym najlepszym trafieniem: komunikat z wyborem, nic się nie uruchamia.
5. Brak trafienia: komunikat z listą akcji projektu, nic nie jest zgadywane.
Dokładne aliasy są unikalne (walidacja). Synonimy mogą się nakładać, i wtedy pytamy.

## Włączanie w projekcie
`compile.actions.enabled` w config projektu. Gdy klucza nie ma: domyślne, czyli skille rdzenia i packi z `"default": "enabled"`. Lista ją zastępuje, nieznane id to błąd.
Wyłączona akcja nie startuje: komunikat "disabled in this project; enable it in the configurator".
`/sox configure`: do fazy 5 tylko komunikat.

## Linie wyzwalaczy
Kompilator dokłada do compiled projektu sekcję "Skill actions" z linią `when <wyzwalacz>, run /sox <akcja>` tylko dla włączonych akcji z wyzwalaczem. Akcja bez wyzwalacza albo wyłączona nic nie kosztuje.

## Stub `~/.claude/CLAUDE.md`
Generuje go `sox install` (`claude_block()` w `modules/tools/scripts/install.py`): linie Safety inline, jeden `@import` pliku `compiled/_GLOBAL/CLAUDE.md` (ścieżka bezwzględna), wzmianka o `/sox`. `_GLOBAL` zawiera teraz też `core/INIT.md` (wcześniej tylko był importowany). Rozszerzenia i profil są w `_GLOBAL`, `RTK.md` zostaje poza blokiem, w pliku użytkownika.
Odpowiedniki dawnych ustawień: `startup.load_rules` i odpowiedź instalatora `style` działają teraz przy kompilacji `_GLOBAL`.

`sox install --plan --only claude-entry` pokazuje, `sox install --yes --only claude-entry` wykonuje (z backupem) tylko stub i `~/.claude/skills`; `settings.json`, Codex i reszta zostają. Pełny `sox install --yes` robi to samo co dotąd plus te zmiany.
Linki w `~/.claude/skills` wskazujące do SocratexAI, poza `sox`, są usuwane. Prawdziwe katalogi (`synced/`) i skille pluginów zostają.
