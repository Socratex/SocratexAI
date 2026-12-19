---
type: spec
title: Przełączniki wizualne (faza 7)
description: Jak działa sekcja Visual (machine-wide) i sox visual: co przełącza, jakie klucze zmienia, jak wyłączyć lot-map zostawiając kropki Flow
updated: 2026-12-19
---

# Przełączniki wizualne (faza 7)

## Po co
Właściciel chce widzieć tylko wybrane elementy wizualne Claude (np. same kropki Flow bez lot-map) bez ręcznej edycji `settings.json`. Decyzja 20 w `SPEC.md`, kryteria V1-V8.

## Jak wyłączyć lot-map i zostawić kropki Flow
1. `python3 "$SOCRATEX_HOME/core/sox" configure` (strona otwiera się w przeglądarce).
2. Sekcja **Visual (machine-wide)**, odznacz „Work map (lot-map)”. „Flow with dots” zostaje zaznaczony.
3. „Review changes”: strona pokazuje listę zmian (lot-map w `enabledPlugins` na false, wpis `pluginConfigs` lot-map znika, lot-map znika z kolejności side-stack).
4. „Confirm and write”: powstaje backup, zapis jest atomowy.
5. Zrestartuj aplikację.

Z terminala to samo: ustaw `visual.lot_map: false` w warstwie lokalnej właściciela, potem `sox visual apply` (tylko plan) i `sox visual apply --yes`.

## Dane
- Inwentaryzacja: `defaults/visual.json` (schemat `core/visual.schema.json`). Pola: id, title, kind (plugin, mod, env, setting), klucz w settings, zależności, opis, komendy instalacji.
- Elementy: `lot_map`, `flow_panel`, `usage_band`, `side_stack`, `task_bar` (przełączalne) oraz `tui` (tylko informacja).
- Config: sekcja `visual` w schemacie configu (boole po id). Brak wartości = domyślna z inwentaryzacji, czyli stan obecny u właściciela (pierwsze uruchomienie niczego nie zmienia).
- Warstwa zapisu z konfiguratora: lokalna warstwa właściciela (`local/overrides`).

## Stan faktyczny
- Plugin: `enabledPlugins` w `settings.json`, obecność w `plugins/installed_plugins.json` (brak = niezainstalowany).
- Mod: wpis katalogu w `env.CLAUDE_CODE_PLUGIN_DIRS`.
- `sox visual list [--json]` pokazuje stan, wartość z configu i rozjazd. Brakujący plugin: „not installed” plus komenda instalacji (nie jest wykonywana).

## Co wolno zmienić (`sox visual apply`)
- `enabledPlugins[<plugin>]` znanych elementów (wyłączenie = false, bez odinstalowania).
- Wpisy mod w `env.CLAUDE_CODE_PLUGIN_DIRS` (flow-panel, task-bar); inne wpisy zostają.
- `pluginConfigs["lot-map@sox-local"]`: znika, gdy lot-map jest wyłączony; po ponownym włączeniu wraca tylko, gdy preferencja instalacji `panel_stack` jest włączona.
- `order` w `~/.config/side-stack/config.json`: tylko nazwy lot-map i flow-panel.
- Reszta `settings.json` zostaje bajt w bajt. Plik musi mieć kanoniczny układ (2 spacje, końcowy newline), inaczej apply odmawia i niczego nie zmienia.
- Domyślnie tylko plan (`--plan`); `--yes` robi backup (`modules/tools/scripts/backup.py`) i zapisuje. Bez zmian: nic nie jest zapisywane i nie powstaje backup.

## Zależności
- side-stack jest potrzebny tylko do ułożenia kilku paneli w jednym oknie. Bez lot-map Flow działa dalej.
- task-bar jest karmiony przez pakiet `progress`, który wymaga `panel-stack`; bez plików postępu nic nie rysuje.

## Instalacja (`sox install`)
- `settings_fragment` nie dopisuje `pluginConfigs` lot-map, gdy lot-map jest wyłączony w `visual`. To usuwa różnicę w `sox install --plan` (preferencja `panel_stack` w `local/install.json` zostaje bez zmian).
- Wyłączony flow-panel nie wraca do `CLAUDE_CODE_PLUGIN_DIRS`; inne mody (task-bar) nie są nadpisywane.
- Pełny install pomija budowanie panel-stack, gdy któryś jego element jest wyłączony.
- Install nigdy nie przełącza `enabledPlugins` wizualnych pluginów.

## Konfigurator (API)
- `POST /api/visual/plan` zwraca listę zmian i `plan_id`; `POST /api/visual/apply` wymaga tego `plan_id` (inny stan: 409, nic nie zapisane).
- Klient podaje tylko `{visual: {id: bool}}`. Nieznane klucze, nie-boole, ścieżki: odrzucone (422/400). Token sesji jak reszta API.

## Testy i ścieżki testowe
- `tests/test_visual.py`. Zmienne `SOX_CLAUDE_DIR` i `SOX_SIDE_STACK_DIR` przekierowują odczyt i zapis na kopię (konfigurator i CLI).
- Weryfikacja wizualna (2026-12-19): serwer na kopii repo i kopii settings, wbudowana przeglądarka: tabela, stan „now: on”, rozjazd po odznaczeniu, lista zmian z potwierdzeniem. Prawdziwy `~/.claude` nietknięty.
