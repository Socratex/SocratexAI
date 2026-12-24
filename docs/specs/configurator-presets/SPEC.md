---
type: spec
title: "Konfigurator: presety i trzy zakładki"
description: GLOBAL, PRESET i PROJECT w jednym widoku; presety to własne preferencje użytkownika, projekt nadpisuje wybrany preset.
updated: 2026-12-24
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
- Tryb `--defaults` (domyślne w manifeście): bez zmian.

## 🧭 Decyzje
- **Łańcuch:** SocratexAI → preset → adapter → grupa → projekt. Grupa to wiedza o rodzinie projektów, preset to styl pracy użytkownika.
- **GLOBAL stoi obok łańcucha:** tylko rzeczy maszyny (reguły wspólne bez `per_project`, paczki, zablokowane hooki, Visual).
- **Zawartość presetu:** wszystko, co jest w PROJECT i ma wartość domyślną: poziomy reguł, akcje, dodatki, profile i ich warianty, hooki, ustawienia Flow.
- **Preset „SocratexAI”:** domyślne z repozytorium (`defaults/configurator.json`, domyślne Flow), bez własnego pliku. Edytować można go tylko w konfiguratorze otwartym w projekcie SocratexAI; zapis zmienia domyślne w repo i przelicza wszystko (zastępuje przycisk „Set default”). Gdzie indziej: podgląd i kopia. Bez zmiany nazwy i usuwania. Czego manifest nie przechowuje, jest zablokowane.
- **Presety użytkownika:** `local/presets/<uuid>.json`; tożsamość to UUID, `name` w środku to tylko etykieta (zmiana nazwy nie rusza projektów). Zastępują ustawienia z SocratexAI własnymi nadpisaniami.
- **Gwiazdka:** dowolny preset może być domyślny (`local/overrides/presets.json`, na maszynie). Używają go nowe projekty, projekty bez pola `preset` i foldery bez projektu. Na start: SocratexAI. Zmiana gwiazdki przelicza to, czego dotyczy.
- **`local/overrides/config.json`:** od teraz tylko klucze maszyny (`visual`, `adapter`, `safety`, `compile.global_load`). Istniejące preferencje przenoszone są raz do presetu „Mine” z gwiazdką (kopia pliku obok), więc nic się nie zmienia. Preferencje dopisane tam później są ignorowane z ostrzeżeniem.
- **Wybór presetu:** pole `preset` (UUID) w `local/projects/<klucz>/project.json` (nie w repo projektu, bo to wybór osoby). Wybranie presetu z gwiazdką usuwa pole, projekt idzie wtedy za gwiazdką.
- **`sox ext enable/disable` bez `--project`:** zapisuje preset z gwiazdką; przy gwiazdce na SocratexAI odmawia.
- **Zapis presetu:** przelicza od razu wszystkie projekty, które go używają. Przed zapisem pokazuje ich listę.
- **„Save default global” (GLOBAL, tylko konfigurator otwarty w SocratexAI):** zapisuje poziomy reguł z zakładki (także niezapisane) jako domyślne w repo, czyli to, co ładuje się po pierwszym pobraniu. Nie rusza pliku maszyny. Apply działa jak dotąd. Bez wysyłania: commit i push robi właściciel. Nie trafiają do domyślnych: reguły wymagane, reguły bez wpisu w manifeście, Visual, paczki.
- **Nagłówek strony:** „SETUP”; etykieta projektu obok zmienia się od razu po wyborze.

## 🖼️ Widok
```
[ 🌐 GLOBAL ]  [ 👤 PRESET: Praca ]  [ 📁 PROJECT ]
PRESET:   [preset ▾]  + nowy  zmień nazwę  ☆ domyślny  usuń
PROJECT:  [projekt ▾]  nadpisuje preset  [preset ▾]
Pokaż: (•) all   ( ) changed
```
- Jedna lista sekcji; zakładka decyduje, którą warstwę się edytuje.
- Sekcja i podsekcja mogą być w GLOBAL i w pozostałych zakładkach; element tylko w GLOBAL albo tylko w łańcuchu.
- Nadpisane w tej warstwie: fioletowy pasek i przycisk ↺ (wraca do odziedziczonego).
- Odziedziczone: szare, dymek mówi skąd.
- Nagłówek sekcji pokazuje liczbę nadpisań; w widoku „changed” licznik jest ukryty.
- „changed”: w PRESET różnice względem SocratexAI, w PROJECT względem łańcucha pod projektem (preset i grupa).
- **Compare** (PRESET: z innym presetem, PROJECT: z innym projektem): tryb tylko do odczytu. Pasek „Comparing to <nazwa>” z przyciskami „Take all differences” i ✕ Exit; filtr „changed” zmienia nazwę na „compared” i pokazuje wiersze różne od porównywanego. Wiersz ma wartość drugiej strony i ⇦ „weź ją”: wartość wchodzi do roboczych zmian jak zwykła edycja (Apply zapisuje, Cancel porzuca). Zmiana zakładki, presetu lub projektu kończy tryb.
- Notatki (📝) są per projekt, presety ich nie mają. W compare projektów wiersz z innymi notatkami (prośba do AI, dopisek reguły) dostaje żółty 📝, a klik otwiera obie notatki w dwóch kolumnach, bez diffa. „Edit my note” otwiera zwykły dialog. API: `/api/compare` (`kind`, `target`), tylko odczyt.
- Selektor projektu przełącza całą stronę na inny zarejestrowany projekt (jeden konfigurator na wiele projektów). Serwer dostaje tylko klucz projektu, ścieżkę bierze z `project.json`. Brak folderu: pozycja wyłączona. Niezapisane zmiany: pytanie przed przełączeniem. Zapamiętany widok projektu pojawia się od razu i jest tylko do przeglądania, dopóki pliki nie zostaną odczytane (CONFIGURATOR.md, Loading in parts).
- Na dole PRESET sekcja „Preset info”: projekty używające presetu, liczba ich nadpisań, „nowy preset z projektu” (jego preset plus jego nadpisania).
- Dymek na nazwie presetu (PRESET i PROJECT): projekty, które go używają.
- Wąski ekran: kontrolki dosuwają się do tytułów, potem przewija się cała strona w poziomie (jeden pasek na dole); nic nie wystaje z ramek.

## ✅ Kryteria akceptacji
1. Trzy zakładki; każdy element jest albo w GLOBAL, albo w PRESET i PROJECT.
2. Zmiana w PRESET zapisuje tylko plik presetu; zmiana w PROJECT tylko konfigurację wybranego projektu.
3. Wartość bez nadpisania w projekcie idzie za presetem po jego zmianie.
4. ↺ usuwa klucz z pliku warstwy (nie zapisuje kopii odziedziczonej wartości).
5. Nowy preset ma tę samą zawartość co kopiowany; preset z projektu to jego preset plus nadpisania.
6. Zapis presetu i zmiana gwiazdki przeliczają dotknięte projekty i pokazują wynik dla każdego.
7. Preset z gwiazdką i wyłączoną regułą `per_project`: folder bez projektu ma notkę, projekt z włączoną regułą ma notkę odwrotną.
8. Bez presetów i kluczy preferencji wynik kompilacji jest identyczny jak przed zmianą; po migracji też.
9. Zmiana nazwy presetu nie zmienia `project.json` ani wyniku kompilacji.
10. SocratexAI da się zapisać tylko z konfiguratora otwartego w projekcie SocratexAI.
11. Przy 320, 380 i 1024 px żaden element nie wystaje poza rodzica; poziomy pasek ma tylko strona i tylko gdy trzeba.

## ⚠️ Przypadki brzegowe
- Usunięcie presetu z gwiazdką albo używanego: odmowa z listą projektów.
- Usunięcie lub zmiana nazwy SocratexAI: niemożliwe.
- Nazwa zajęta (bez względu na wielkość liter), pusta, za długa: odmowa.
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
4. Uwagi właściciela: preset SocratexAI, UUID, gwiazdka, migracja, przełącznik projektów, Preset info, wąski ekran.

## 🧩 Ryzyka i założenia
- Założenie: „changed” w presecie znaczy różnice względem SocratexAI.
- Ryzyko: notki „nie stosuj” są słabsze niż brak tekstu reguły.
- Ryzyko: `configurator.html` jest duży; etap 3 to głównie jego przebudowa.
