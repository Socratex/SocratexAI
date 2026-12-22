---
type: spec
title: "Konfigurator: presety i trzy zakładki"
description: GLOBAL, PRESET i PROJECT w jednym widoku; presety to własne preferencje użytkownika, projekt nadpisuje wybrany preset.
updated: 2026-12-22
status: accepted
---

# Konfigurator: presety i trzy zakładki

## 🎯 Cel
Każdy ustawia własne preferencje, niezależne od propozycji SocratexAI, i osobno nadpisuje je per projekt. Widać, skąd bierze się każda wartość.

## 🚫 Poza zakresem
- Codex: jego `AGENTS.md` nie jest filtrowany (jak dziś).
- Oszczędzanie tokenów na wyłączonych regułach wspólnych (tekst zostaje w `_GLOBAL`, działa notka).
- Dziedziczenie presetu po presecie.
- Zmiana treści reguł z poziomu presetu (dopiski zostają w projekcie).
- Tryb `--defaults` i przycisk „Set default” (domyślne SocratexAI): bez zmian.

## 🧭 Decyzje
- **Łańcuch:** SocratexAI → preset → grupa → projekt. Grupa to wiedza o rodzinie projektów, preset to styl pracy użytkownika.
- **GLOBAL stoi obok łańcucha:** tylko rzeczy maszyny (reguły wspólne bez `per_project`, paczki, zablokowane hooki, Visual).
- **Zawartość presetu:** wszystko, co dziś jest w PROJECT i ma wartość domyślną: poziomy reguł, akcje, dodatki, profile i ich warianty, hooki, ustawienia Flow.
- **Preset `default`:** to dzisiejsza warstwa użytkownika `local/overrides/config.json` (bez migracji). Klucze maszyny z tego pliku (`visual`, `adapter`, `safety`, `compile.global_load`) należą do GLOBAL.
- **Inne presety:** `local/presets/<nazwa>.json`. Zastępują preferencje z `default`, nie nakładają się na nie. Nowy preset startuje jako kopia oglądanego.
- **Wybór presetu:** pole `preset` w `local/projects/<klucz>/project.json` (nie w repo projektu, bo to wybór osoby). Brak pola = `default`.
- **Foldery bez projektu:** działa preset `default`. Wyłączone przez niego reguły `per_project` dostają notkę w `_GLOBAL`; projekt może je włączyć z powrotem notką w swojej części.
- **Zapis presetu:** przelicza od razu wszystkie projekty, które go używają. Przed zapisem pokazuje ich listę.

## 🖼️ Widok
```
[ 🌐 GLOBAL ]  [ 👤 PRESET: default ▾ ]  [ 📁 PROJECT ]
                 + nowy   kopiuj   usuń
Edytujesz preset „default” · używają go: 4 projekty
Pokaż: (•) wszystko   ( ) tylko zmienione
```
- Jedna lista sekcji; zakładka decyduje, którą warstwę się edytuje. Zastępuje dzisiejsze nagłówki GLOBAL / PROJECT.
- Sekcja i podsekcja mogą być w GLOBAL i w pozostałych zakładkach; element tylko w GLOBAL albo tylko w łańcuchu.
- Nadpisane w tej warstwie: fioletowy pasek i przycisk ↺ (wraca do odziedziczonego).
- Odziedziczone: szare, dymek mówi skąd.
- Nagłówek sekcji pokazuje liczbę nadpisań.
- „Tylko zmienione”: w PRESET różnice względem SocratexAI, w PROJECT względem łańcucha pod projektem (preset i grupa).
- Zakładka PROJECT ma nagłówek „nadpisuje preset <nazwa>” i wybór presetu projektu.
- Dymek na nazwie presetu: lista projektów, które go używają.

## ✅ Kryteria akceptacji
1. Trzy zakładki; każdy element jest albo w GLOBAL, albo w PRESET i PROJECT.
2. Zmiana w PRESET zapisuje tylko plik presetu; zmiana w PROJECT tylko konfigurację projektu.
3. Wartość bez nadpisania w projekcie idzie za presetem po jego zmianie.
4. ↺ usuwa klucz z pliku warstwy (nie zapisuje kopii odziedziczonej wartości).
5. Nowy preset ma tę samą zawartość co kopiowany.
6. Zapis presetu przelicza wszystkie jego projekty i pokazuje wynik dla każdego.
7. Preset `default` z wyłączoną regułą `per_project`: folder bez projektu ma notkę, projekt z włączoną regułą ma notkę odwrotną.
8. Bez presetów w `local/presets` i bez pola `preset` wynik kompilacji jest identyczny jak przed zmianą.
9. Dymek presetu wymienia dokładnie projekty, które go używają.

## ⚠️ Przypadki brzegowe
- Usunięcie presetu, którego używają projekty: odmowa z listą projektów.
- Usunięcie `default`: niemożliwe.
- Nazwa zajęta, pusta lub ze znakami niedozwolonymi w nazwie pliku: odmowa.
- Projekt wskazuje preset, którego nie ma: błąd kompilacji z nazwą pliku; hook startu sesji spada na `sox context`.
- Przeliczenie jednego projektu się nie udaje: preset zapisany, reszta przeliczona, nieudany pokazany z powodem i ze starym tekstem.
- Plik zmieniony na dysku po otwarciu strony: konflikt, nic nie zapisujemy.
- Klucz nieedytowalny w manifeście (`editable: false`): zablokowany w PRESET i PROJECT.
- Projekt w trybie `storage repo`: ustawienia projektu jadą z repo i wygrywają z lokalnym presetem.

## 🧪 Weryfikacja
- Testy przed implementacją: `tests/test_presets.py` (kryteria 2–8, przypadki brzegowe).
- `python -m pytest -q tests`: żadnych nowych błędów względem stanu sprzed zmiany (dziś 24 stare).
- Ręcznie w przeglądarce: trzy zakładki, ↺, filtr „tylko zmienione”, dymek presetu.

## 🪜 Etapy
1. Warstwa presetu w `core.py` i kompilatorze + testy (bez UI).
2. API: lista, nowy, kopiuj, usuń, zapis z przeliczeniem.
3. Zakładki, dziedziczenie i ↺ na stronie.

## 🧩 Ryzyka i założenia
- Założenie: „różnice z defaultem” w presecie znaczą różnice względem SocratexAI (dla presetu `default` inne odniesienie nie ma sensu).
- Ryzyko: notki „nie stosuj” są słabsze niż brak tekstu reguły.
- Ryzyko: `configurator.html` jest duży; etap 3 to głównie jego przebudowa.
