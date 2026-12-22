---
type: spec
title: Konfigurator HTML (faza 5)
description: Jak działa sox configure, co zapisuje, jak liczy tokeny i czym się zabezpiecza
updated: 2026-12-22
---

# Konfigurator HTML (faza 5)

## Uruchomienie
```
python3 "$SOCRATEX_HOME/core/sox" configure [--project <katalog>] [--no-open] [--port N]
```
- Bez `--project` bierze bieżący katalog. Serwer słucha na `127.0.0.1` (zwykły port 47615, gdy zajęty to losowy wolny), wypisuje adres z tokenem i otwiera przeglądarkę (`--no-open` pomija).
- W sesji Claude: `/sox configure` uruchamia to samo w tle i podaje adres.
- Kończy się po zamknięciu strony (sygnał bye plus heartbeat co 5 s, limit 150 s bez sygnału) albo po 15 minutach bez żadnego żądania (`--idle-timeout`).

## Co pokazuje
- Sekcje rozwijane: Global (tylko koszt, wspólne dla wszystkich projektów), potem warstwy projektu (preferencje, grupa, pliki repo, projekt), na końcu akcje skilli.
- Wewnątrz warstwy podsekcje to grupy reguł (prefiks id: code-style, commits, plan-com, ...). Każdy wiersz: checkbox, id, tytuł, źródło, koszt w tokenach.
- Pola pochodzą ze schematu `compile` w `core/config.schema.json` (tytuły, opisy, enum trybu) i z indeksu reguł; nic nie jest wpisane ręcznie.
- Reguły `required` i `shared` są zaznaczone i zablokowane, pliki bez markerów też (cały plik, bez wyboru).
- Tryb `all` blokuje wiersze; zmiana trybu zachowuje obecny zestaw (all -> include zaczyna od wszystkiego, include <-> exclude odwraca zbiór).
- Zależności: zaznaczenie reguły dodaje jej `requires` (tranzytywnie), odznaczenie usuwa reguły od niej zależne i mówi o tym. Konflikt blokuje dodanie reguły (komunikat, co odznaczyć). Reguły required nie dają się usunąć razem z zależnością.

## Poziomy ładowania (faza 8)
- Każda reguła, grupa i warstwa ma wybór `always` / `on-demand` / `off` (pole `compile.load`: `layers`, `groups`, `ids`). Pierwszeństwo: id w config, grupa, warstwa, wbudowana tabela `defaults/load-levels.json`, domyślny poziom. Przy grupie lub warstwie o różnych poziomach pokazuje się „mixed”.
- `required` zawsze `always`; `off` dla required kompilator odrzuca. Stary wybór `compile.rules` (include/exclude) działa jak dawniej: `off` to reguła spoza wyboru.
- Na górze dwa koszty osobno: „always” (global + projekt, ładowane zawsze) i „on demand” (czytane z `compiled/<projekt>/rules/<id>.md` dopiero, gdy warunek zachodzi).
- Odznaczone `on-demand` w podglądzie nie zmniejsza sumy „always”, tylko przesuwa koszt do „on demand”.

## Koszt w tokenach
- Ten sam rachunek co `sox compile --measure`: znaki / 4. Suma na górze to wynik `compile_project(dry_run)` dla bieżącego wyboru: `_GLOBAL` + część projektowa. Bez zmian config zgadza się z `--measure` co do znaku (test).
- Wiersz i grupa pokazują tokeny z samego tekstu reguł (bez nagłówków składanych przez kompilator), stąd drobna różnica do sumy.
- Wskaźnik limitu hooka jest informacyjny: od fazy 3a część projektowa idzie przez `CLAUDE.local.md` bez limitu.

## Tabs
Spec: `docs/specs/configurator-presets/SPEC.md`. Tabs GLOBAL, PRESET, PROJECT edit one layer each; `--defaults` mode has no tabs (two dividers, as before).

- PRESET: selector, `+ new` (copy of the shown one), Rename, set as default (star), Delete (refused for SocratexAI, the starred and used presets). Bottom section "Preset info": projects using it, their override counts, new preset from a project. Lists only what a preset can set.
- GLOBAL, only when opened in the SocratexAI project: "Save default global" (`/api/global/default`) ships the rule levels (manifest defaults) and the Visual switches (`defaults/visual.json`) on the tab, unsaved ones included: what a fresh install loads. The machine file is not written. Required rules, rules without a manifest entry and installed packs are not shipped. Apply is unchanged.
- The page heading is "SETUP". The pill beside it names the selected project at once; the page is inert until that project has loaded.
- SocratexAI preset: the repo defaults. Editable only when the configurator was opened in the SocratexAI project; saving writes the manifest and flow defaults and recompiles everything (no "Set default" button). View only elsewhere.
- PROJECT: "[project] overrides preset [preset]". The project selector switches the whole page (`X-Project` header holds the key; the server resolves the path). Also project files, local changes, project info.
- Hovering a preset name lists the projects that use it.
- Set in the open layer: purple bar, reset button, count in the section header (hidden in the "changed" view). Inherited: grey, the tooltip names the source.
- Apply writes the open tab only: GLOBAL `compile.global_load` (`/api/global/save`), PRESET the preset file (`/api/preset/save`; the dialog lists the projects to recompile, the banner shows each result), PROJECT the project's own files (`/api/project/save`). The server keeps running.
- Only changed keys are written; reset removes the key. A file changed on disk since load gives a conflict and nothing is written (Cancel reloads).
- Unsaved changes: switching tab, preset or project asks first.
- Assigned preset file missing: the page opens with a banner and shows the starred one; compiling that project still fails until another preset is picked.
- Narrow window: gaps and title widths shrink, then the page scrolls sideways; sections and tables have no scrollbars of their own.

## Zapis
Poniżej stary zapis całości (`/api/save`); strona go już nie używa.

- Plik: warstwa project-private projektu, czyli `config.json` w katalogu danych projektu (storage `local`: `local/projects/<klucz>/`, storage `repo`: `<repo>/.socratex-ai/`). Ścieżkę wylicza serwer, klient jej nie podaje.
- Zapisuje `compile.rules` (mode, groups, ids; grupa trafia do `groups` tylko gdy wszystkie jej reguły są wybrane) i `compile.actions.enabled` tylko gdy właściciel zmienił akcje. Pozostałe klucze pliku zostają.
- Kolejność: walidacja schematem, próba kompilacji (dry run), zapis atomowy, ponowna walidacja pliku, kompilacja. Błąd po zapisie przywraca stary plik.
- Dowiązanie `CLAUDE.local.md` jest odświeżane tylko gdy projekt już je ma; nowe nie powstaje.
- Projekt bez `project.json` w `local/projects` nie zapisuje się (komunikat: `sox project init`).
- Błędy serwera pokazane w bannerze, a wiersze reguł wymienione w błędzie są podświetlone.

## Bezpieczeństwo
- Tylko `127.0.0.1`, bez tokena (to nakładka na lokalne pliki). Serwer wyłącza się po zapisie konfiguracji, po zamknięciu strony i po bezczynności.
- Sprawdzany `Host` (obrona przed DNS rebinding) i `Origin`; POST wymaga `application/json`, treść do 256 KB.
- Nagłówki: CSP bez zewnętrznych zasobów, `X-Frame-Options: DENY`, `no-store`.
- Żadnych ścieżek od klienta; nieznane klucze w wyborze są odrzucane.

## Pliki
- `core/configurator.py` serwer i logika (stdlib), `core/configurator.html` strona (vanilla JS, bez CDN), `core/sox configure`.
- `core/compiler.py`: `compile_project(..., actions=...)` pozwala podejrzeć wybór akcji, którego jeszcze nie ma w config.
- Testy: `tests/test_configurator.py`, `tests/test_configurator_load.py`.

## Weryfikacja wizualna (2026-12-19)
Serwer na kopii repo w katalogu tymczasowym, strona w wbudowanej przeglądarce: tryb ciemny i jasny czytelne, tabela code-style z checkboxami, odznaczenie reguły zmniejsza sumę (o koszt reguły), Save zapisuje config i kompiluje, banner z wynikiem i informacją o następnej sesji.

## Loading in parts

- `GET /api/state` returns what the rows need (about 0.3 s). `GET /api/details` follows with the slow parts: tool versions (git calls) and the project folder size.
- Each file is read and validated once per request (`core.read_memo`, used by the read-only calls only). The memo ends with the request, so an edit or a save is never hidden by it.
- The page keeps the last state of every project: in memory, and in `localStorage` without comments, notes, local changes, project rule texts, documentation channels, setting values and file hashes.
- A remembered view is drawn at once and can only be browsed. Changing and saving start when the files were read; that redraw keeps open sections and scroll.
- The browser cache belongs to one address, so the usual port matters. A new code version, another SocratexAI root or mode does not read an old entry.
- The spinner next to the project name runs until no request is pending. Answers for a project left in the meantime are dropped.

## Sekcja Visual (faza 7)
Osobna sekcja „Visual” (przełączniki wizualnych pluginów Claude, własny przepływ Review changes i Confirm and write): `VISUAL.md`.

## Feature tree

The page groups rules by what they do (communication, thinking, code, workflow, agents, memory, safety, tools, business, project), not by where they live. The grouping is data: the `tree` of `defaults/configurator.json` (`core/features.py` validates and resolves it). A row goes to the first `map` entry whose `id` glob (and optional `layer`) matches; no match means the `other` branch, and `tests/test_features.py` fails when a rule shipped in the repo is unsorted. The page has three tabs (see Tabs below); a section may appear under GLOBAL and under the other two, an element under one side. GLOBAL holds only what has to apply to the whole machine (machine-wide rules, installed packs, locked hooks, visual switches); what a preset or a project config stores (actions, extensions, profiles, hook switches, project rules, Flow settings) is under PRESET and PROJECT. A machine-wide rule whose manifest entry says `per_project` is listed there as an on/off switch: its text stays in _GLOBAL (folders without a project keep it), and switching it off writes `compile.load.ids.<id>: off` in that layer, which adds a "do not apply here" note to the project part. Codex's AGENTS.md is not filtered. A machine-wide rule also carries a "global" badge. A branch's load level is written per rule id, each scope in its own config layer.

## Options section

`core/options.py` lists profiles (`modules/profiles/`), extensions (`modules/extensions/`) and packs (`packs/`). Profiles and extensions live in the config keys `profiles` and `extensions`; the page stores them in the project config in one of three modes: `default` (key absent), `append` (`$append` / `$remove`) or `replace` (plain list). `plan` builds the value and `verify` re-reads the merged config after the write: when it differs from the request the old file is restored. Writing needs the plan id of a reviewed plan. Packs are not config: the page shows the pack's own `--plan` output and, after a confirm, runs `core/pack.py install|remove --yes` (which backs up first when the pack changes agent config). Names that differ only by `-tool` or `-sync` are shown as providers of one function (advisor profile and advisor-tool extension). Hooks and profile variants are config maps, written the same way (only names that changed; plan id bound to the exact project file, so a hand edit in between makes the plan stale).

## Hook switches and profile variants

`defaults/hooks.json` lists the shipped hooks. A hook with `switch: true` (`session_compiled`, `uce_check`) asks `core/hookswitch.py` at run time; the merged config key `hooks.<name>: false` turns it off, so no settings file changes. It fails open (a broken read leaves the hook on) but prints one stderr line saying what was broken. The project is the git top folder of the working folder. `guard` and `logguard` have no switch and the planner refuses them. A project's own switch can be removed (`null` in the request): the default applies again.
`profile_variants.<profile>` names a variant folder of a profile (`modules/profiles/advisor/SocratexDev`). The advisor tools read it through `advisor_profile.profile_dir()` (env `ADVISOR_PROFILE` first, then the key for the git project of the current folder, then the current folder); an unknown name is an error. `options.variants_of` is the one rule for what counts as a variant, shared by the page and the tools. Note: while a variant is set, the advisor tools run from another profile folder are redirected to the variant; set `ADVISOR_PROFILE` to override.

## Rule overrides

A rule marker may carry `overrides=<id> mode=replace|append` (both together). `replace` drops the overridden rule from the project part and the overriding rule takes its place; `append` keeps both. The overriding rule must come after the rule it overrides (a later layer or a later place in the file). A machine-wide rule can only be appended to, because every project shares the machine-wide part; a required rule cannot be replaced; an override cannot point at another override. The page shows "replaces X" or "appends to X" on the overriding rule; undoing it means removing the marker in the source. A rule that `requires` a replaced rule is not rewired: it is satisfied by the replacement only when the replacement keeps the same meaning.

## One tree for rules, actions and options

the `tree` of `defaults/configurator.json` maps four more kinds besides rules: `action`, `profile`, `extension` (also by catalog `category`) and `pack`. Each sub-feature shows its rules (with load levels), its skill actions and its options in that order. The "Options" section at the bottom only holds what is not per row: how this project stores the profile and extension lists (default, append, replace), the provider selector and the review button.
