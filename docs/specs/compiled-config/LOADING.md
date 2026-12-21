---
type: spec-note
title: Jak wczytać compiled projektu bez limitu hooka
description: Test pięciu natywnych dróg wczytania dużego pliku (36 tys. znaków) do sesji Claude dla jednego projektu, z rekomendacją
updated: 2026-12-19
---

# Jak wczytać compiled projektu bez limitu hooka

## Test
Prawdziwy `claude -p` (model haiku), katalogi testowe pod `$HOME` (pod `/tmp` `CLAUDE.md` nie jest ładowany). Plik testowy 36 293 znaki, znaczniki na początku, w środku i na końcu. Pytanie: które znaczniki są w kontekście. Katalogi sprzątnięte po teście. Nic nie zmieniono w `~/.claude` ani w prawdziwych repo.

## Wyniki

| # | Kandydat | Plik >10 tys. znaków w całości | Tylko jeden projekt | Desktop bez flag CLI | Zapis w repo | Zmiana w `~/.claude` |
|---|---|---|---|---|---|---|
| 1a | `--add-dir` + env `CLAUDE_CODE_ADDITIONAL_DIRECTORIES_CLAUDE_MD=1`, `CLAUDE.md` w katalogu dodatkowym | tak (3/3). Bez zmiennej: nie | tak, jeśli flaga dotyczy sesji | nie (flaga CLI) | nie | brak |
| 1b | to samo przez `.claude/settings.local.json` (`permissions.additionalDirectories` + `env`) | nie (0/3, także gdy zmienna jest w powłoce) | tak | tak | tak (plik lokalny w `.claude/`) | brak |
| 2a | `CLAUDE.local.md` jako dowiązanie do `compiled/<projekt>/CLAUDE.md` | tak (3/3) | tak | tak (zwykły plik projektu) | tak, plik poza gitem przez `.git/info/exclude` (`git status` czysty) | brak |
| 2a' | `CLAUDE.local.md` z kopią pliku (zwykły plik) | tak (3/3) | tak | tak | jak wyżej | brak |
| 2a'' | `CLAUDE.local.md` albo `CLAUDE.md` z `@/ścieżka/bezwzględna` poza projektem | nie (0/3, zostaje sama linia importu; w `-p` nie ma zgody na import zewnętrzny, w aplikacji nieznane) | tak | nieznane | jak wyżej | brak |
| 2b | `CLAUDE.md` jako dowiązanie do compiled | tak (3/3) | tak | tak | tak, ścieżka śledzona przez git, ukrycie tylko przez exclude | brak |
| 3 | `.claude/rules/x.md` z `paths: ["src/**"]` | tak, ale dopiero po odczycie pasującego pliku; na starcie 0/3 | tak (reguły projektu); `~/.claude/rules` działałyby dla wszystkich | tak | tak dla reguł projektu; dla użytkownika nie, ale nie jest jednoprojektowy na starcie | tak (nowe pliki w `~/.claude/rules`) |
| 4 | `@import` w nadrzędnym `CLAUDE.md` (`PhpstormProjects/CLAUDE.md`) | nie (0/3 przy ścieżce poza katalogiem; import jest statyczny) | nie: ładuje się dla wszystkich podkatalogów, a wybór pliku zależnie od projektu nie istnieje | tak | tak (plik nadrzędny) | brak |
| 5 | hook SessionStart | nie: limit 10 tys. znaków (zmierzone w fazie 1) | tak | tak | nie | rejestracja hooka |

Dodatkowo z dokumentacji (agent `claude-code-guide`, nie sprawdzone testem): `claudeMdExcludes` tylko wyłącza pliki; styl wyjścia (`outputStyle`) daje się wybrać per projekt, ale to mechanizm stylu, nie wiedzy; `--append-system-prompt` to tylko flaga CLI; brak ustawienia wskazującego plik instrukcji; brak udokumentowanego limitu rozmiaru `CLAUDE.md`. Dokumentacja zaleca `CLAUDE.local.md` w katalogu głównym projektu i dopisanie go do ignorowanych.

Wyciek: katalog bez żadnego z mechanizmów, uruchomiony obok projektów z `CLAUDE.local.md` i z `CLAUDE.md`-dowiązaniem, nie dostał treści (0/3).

## Rekomendacja
`CLAUDE.local.md` w katalogu głównym projektu jako **zwykły plik albo dowiązanie symboliczne** do `compiled/<projekt>/CLAUDE.md`, ukryty przez `.git/info/exclude`.
- Ładuje się przy starcie, w całości, tylko w tym projekcie, w aplikacji desktopowej bez żadnych flag.
- Nie zmienia śledzonych plików repo (zapis `.git/info/exclude` i jednego pliku lokalnego).
- Brak zmian w `~/.claude`.

Koszt wdrożenia (mały): komenda `sox compile --project` (albo hook SessionStart) po kompilacji tworzy lub odświeża dowiązanie `CLAUDE.local.md` i dopisuje nazwę do `.git/info/exclude` (idempotentnie). Hook zostaje tylko do komunikatów i fallbacku. Kolejność kompilacji w hooku musi być przed ładowaniem pliku przez Claude Code: hook SessionStart działa po wczytaniu pamięci, więc zmiana źródeł dociera dopiero do następnej sesji, chyba że kompilację uruchomi `sox compile` poza sesją (np. po commicie, przy `sox install`).

Ryzyka:
- Dowiązanie wymaga, by `compiled/` istniało na tej maszynie. Zwykły plik (kopia) tego nie wymaga, ale się starzeje; dowiązanie nigdy.
- Projekty bez katalogu `.git` (np. Riftbound Vanguard) nie mają `.git/info/exclude`; tam trzeba innego ukrycia albo zgody na wpis w `.gitignore`.
- Pliki `CLAUDE.local.md` istniejące już w projektach nie mogą zostać nadpisane (kompilator sprawdza własny znacznik albo dowiązanie).
- Test w `claude -p` plus weryfikacja w aplikacji desktopowej (patrz niżej, D1).

Warianty zapasowe: 1a (działa, ale wymaga flagi CLI, więc nie w aplikacji), 5 w kawałkach poniżej 10 tys. znaków (niesprawdzone).

## D1: weryfikacja w aplikacji desktopowej (2026-12-19)
Katalog testowy pod `$HOME` z repo git, `CLAUDE.local.md` jako dowiązanie do pliku 38 568 znaków (znaczniki na początku, w środku i na końcu), wpis w `.git/info/exclude`. Nowa sesja Code w tym katalogu: właściciel widzi wszystkie trzy znaczniki, plik nieobcięty. **Wynik: działa** (zwykły plik projektu ładowany w całości, bez limitu hooka).

## Wdrożenie (faza 3a)
- `sox compile --project <katalog repo>` tworzy dowiązanie `CLAUDE.local.md` -> `compiled/<projekt>/CLAUDE.md` i dopisuje do `info/exclude` dwie linie (komentarz znacznikowy i `CLAUDE.local.md`). Powtórzenie nic nie zmienia.
- Cudzy `CLAUDE.local.md` (zwykły plik albo dowiązanie gdzie indziej): ostrzeżenie, brak zmiany.
- Katalog bez `.git`: dowiązanie powstaje, ale nic nie jest ukryte; komunikat prosi o decyzję właściciela (własny plik ignorowania w tym katalogu albo globalny `core.excludesFile`; narzędzie nie zmienia globalnych ustawień gita).
- `sox compile --clean --project <katalog repo>` usuwa tylko własne dowiązanie (wskazujące do `compiled/`) i wpis z naszym znacznikiem.
- Hook SessionStart kompiluje z `--no-link` (nic nie tworzy w repo); gdy dowiązanie wskazuje na aktualny compiled, podaje krótki komunikat, bez treści. Zmiana źródeł działa od następnej sesji.
- Włączenie dla prawdziwego projektu: `python3 $SOCRATEX_HOME/core/sox compile --project <katalog repo>`.

## Poziomy ładowania (faza 8)
- Reguła ma poziom `always` (pełny tekst w compiled), `on-demand` (w compiled tylko linia indeksu; pełny tekst w `compiled/<projekt>/rules/<id>.md`) albo `off`. Dotyczy też `_GLOBAL` (`compiled/_GLOBAL/rules/`).
- Indeks stoi pod nagłówkiem „Rules on demand (not loaded)”: warunek („Read when ...”), potem id; ścieżka pliku to wzorzec `<katalog>/rules/<id>.md`.
- Domyślne poziomy odtwarzają 3.1: rdzeń, styl, trasowanie i małe PROJECT.md `always`; preferencje, grupy, DOMAIN, DEVIATIONS `on-demand`. Wbudowane wyjątki globalne: `defaults/load-levels.json`. Wybór własny: `compile.load` w config (konfigurator ma pola).
- Wiersze DIRECTIVES wracają do compiled jako lista „kiedy -> dokument”.
- Model dociera do reguły po id przez Read pliku z indeksu (test na prawdziwym `claude -p`: MEASUREMENTS.md, Faza 8). Treść on-demand nie jest w kontekście sesji.
