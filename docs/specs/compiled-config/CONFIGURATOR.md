---
type: spec
title: Konfigurator HTML (faza 5)
description: Jak działa sox configure, co zapisuje, jak liczy tokeny i czym się zabezpiecza
updated: 2026-12-19
---

# Konfigurator HTML (faza 5)

## Uruchomienie
```
python3 "$SOCRATEX_HOME/core/sox" configure [--project <katalog>] [--no-open] [--port N]
```
- Bez `--project` bierze bieżący katalog. Serwer słucha na `127.0.0.1` (losowy wolny port), wypisuje adres z tokenem i otwiera przeglądarkę (`--no-open` pomija).
- W sesji Claude: `/sox configure` uruchamia to samo w tle i podaje adres.
- Kończy się po zamknięciu strony (sygnał bye plus heartbeat co 5 s, limit 150 s bez sygnału) albo po 15 minutach bez żadnego żądania (`--idle-timeout`).

## Co pokazuje
- Sekcje rozwijane: Global (tylko koszt, wspólne dla wszystkich projektów), potem warstwy projektu (preferencje, grupa, pliki repo, projekt), na końcu akcje skilli.
- Wewnątrz warstwy podsekcje to grupy reguł (prefiks id: code-style, commits, plan-com, ...). Każdy wiersz: checkbox, id, tytuł, źródło, koszt w tokenach.
- Pola pochodzą ze schematu `compile` w `core/config.schema.json` (tytuły, opisy, enum trybu) i z indeksu reguł; nic nie jest wpisane ręcznie.
- Reguły `required` i `shared` są zaznaczone i zablokowane, pliki bez markerów też (cały plik, bez wyboru).
- Tryb `all` blokuje wiersze; zmiana trybu zachowuje obecny zestaw (all -> include zaczyna od wszystkiego, include <-> exclude odwraca zbiór).
- Zależności: zaznaczenie reguły dodaje jej `requires` (tranzytywnie), odznaczenie usuwa reguły od niej zależne i mówi o tym. Konflikt blokuje dodanie reguły (komunikat, co odznaczyć). Reguły required nie dają się usunąć razem z zależnością.

## Koszt w tokenach
- Ten sam rachunek co `sox compile --measure`: znaki / 4. Suma na górze to wynik `compile_project(dry_run)` dla bieżącego wyboru: `_GLOBAL` + część projektowa. Bez zmian config zgadza się z `--measure` co do znaku (test).
- Wiersz i grupa pokazują tokeny z samego tekstu reguł (bez nagłówków składanych przez kompilator), stąd drobna różnica do sumy.
- Wskaźnik limitu hooka jest informacyjny: od fazy 3a część projektowa idzie przez `CLAUDE.local.md` bez limitu.

## Zapis
- Plik: warstwa project-private projektu, czyli `config.json` w katalogu danych projektu (storage `local`: `local/projects/<klucz>/`, storage `repo`: `<repo>/.socratex-ai/`). Ścieżkę wylicza serwer, klient jej nie podaje.
- Zapisuje `compile.rules` (mode, groups, ids; grupa trafia do `groups` tylko gdy wszystkie jej reguły są wybrane) i `compile.actions.enabled` tylko gdy właściciel zmienił akcje. Pozostałe klucze pliku zostają.
- Kolejność: walidacja schematem, próba kompilacji (dry run), zapis atomowy, ponowna walidacja pliku, kompilacja. Błąd po zapisie przywraca stary plik.
- Dowiązanie `CLAUDE.local.md` jest odświeżane tylko gdy projekt już je ma; nowe nie powstaje.
- Projekt bez `project.json` w `local/projects` nie zapisuje się (komunikat: `sox project init`).
- Błędy serwera pokazane w bannerze, a wiersze reguł wymienione w błędzie są podświetlone.

## Bezpieczeństwo
- Tylko `127.0.0.1`. Token sesji w adresie strony, potem nagłówek `X-Sox-Token` (strona zapamiętuje go w sessionStorage i czyści adres).
- Sprawdzany `Host` (obrona przed DNS rebinding) i `Origin`; POST wymaga `application/json`, treść do 256 KB.
- Nagłówki: CSP bez zewnętrznych zasobów, `X-Frame-Options: DENY`, `no-store`.
- Żadnych ścieżek od klienta; nieznane klucze w wyborze są odrzucane.

## Pliki
- `core/configurator.py` serwer i logika (stdlib), `core/configurator.html` strona (vanilla JS, bez CDN), `core/sox configure`.
- `core/compiler.py`: `compile_project(..., actions=...)` pozwala podejrzeć wybór akcji, którego jeszcze nie ma w config.
- Testy: `tests/test_configurator.py`.

## Weryfikacja wizualna (2026-12-19)
Serwer na kopii repo w katalogu tymczasowym, strona w wbudowanej przeglądarce: tryb ciemny i jasny czytelne, tabela code-style z checkboxami, odznaczenie reguły zmniejsza sumę (o koszt reguły), Save zapisuje config i kompiluje, banner z wynikiem i informacją o następnej sesji.
