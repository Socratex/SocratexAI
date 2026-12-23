---
type: spec
title: "Konfigurator: jedno źródło prawdy"
description: Opis każdej rzeczy przy niej samej, ustawienia osobno, strażnicy i podział strony oraz serwera.
updated: 2026-12-23
status: accepted
---

# Konfigurator: jedno źródło prawdy

## 🎯 Cel
Dodanie lub zmiana rzeczy (reguły, skilla, dodatku, panelu, paczki) to zmiana w jednym miejscu.  
Wiadomo, co gdzie leży, a błąd wychodzi sam, zanim trafi do gita.

## 📍 Stan dziś
- Nazwy, opisy, układ sekcji i domyślne włączenia: jeden duży `defaults/configurator.json`.
- Dodatki mają drugi opis we własnych plikach (`modules/extensions/`).
- Ocena i jej powód: rejestr `docs/IMPROVEMENTS.json` (dziś zgodny z plikami dodatków, ale utrzymywany ręcznie).
- Panele: osobny spis `defaults/visual.json`.
- O sekcji wiersza decyduje długa lista wzorców; liczy się kolejność.
- Strona ma ręczne wyjątki, żeby nie pokazać czegoś dwa razy.
- CI nie uruchamia testów z `tests/`, a część z nich jest czerwona.

## 🚫 Poza zakresem
- Nowy wygląd strony i nowe funkcje.
- Zmiana treści reguł.
- Zmiana układu warstw ustawień (SocratexAI, preset, grupa, projekt) i ich plików w `local/`.
- Zmiana identyfikatorów: stare konfiguracje projektów działają bez migracji.

## ✅ Decyzje
1. **Opis mieszka przy rzeczy** (wybór właściciela). Dodanie rzeczy nie wymaga wpisu w katalogu.
2. **Domyślne włączenia w osobnym pliku** (wybór właściciela). Zapis ze strony nie miesza się ze zmianami opisów.
3. **Najpierw zielone testy** (wybór właściciela). Inaczej strażnik niczego nie pilnuje.
4. **Najpierw dane, potem kod** (wybór właściciela). Każdy etap działa sam i ma osobny commit.
5. **Katalog powstaje w pamięci** przy starcie. Nie ma wygenerowanego pliku, który mógłby się zestarzeć.
6. **Strona tylko rysuje.** Sekcję, zasięg i rodzaj przełącznika podaje serwer.

## 🗂️ Co gdzie leży po zmianie

| Co | Gdzie | Zmienia |
|---|---|---|
| Opis reguły | blok przy znaczniku reguły w jej dokumencie | człowiek lub agent |
| Opis skilla i akcji | `skills/<nazwa>/sox.json` | jw. |
| Opis dodatku z zewnątrz | `modules/extensions/<nazwa>.json` | jw. |
| Opis panelu, paczki, hooka, profilu | `sox.json` w folderze rzeczy (hooki i ustawienia flow: przy swoim pliku) | jw. |
| Drzewo sekcji (nazwy i kolejność) | `defaults/sections.json` | rzadko |
| Domyślne włączenia i poziomy | `defaults/settings.json` | strona konfiguratora |
| Pomysły bez rzeczy | `docs/IMPROVEMENTS.json` | rejestr pomysłów |

Jeden rekord rzeczy: `id`, `title`, `description`, `section`, `scope` (maszyna lub projekt), `verdict` (status, powód, data).  
Do tego pola jej rodzaju (instalacja, aliasy, klucz przełącznika).

Blok przy regule (kompilator wycina go, więc nie kosztuje kontekstu):

```
<!-- rule: code-style.comments
title: 💬 Comments
description: Names and structure explain the code.
section: code.style
-->
```

## 🔩 Etapy
0. **Zielone testy.** Każdy czerwony: naprawić, usunąć (gdy tylko kopiuje konfigurację) albo pominąć z zapisanym powodem (ograniczenia Windows). CI uruchamia `tests/`.
1. **Migawka.** Zapisać, co dziś zwraca strona i kompilator; to wzorzec do porównania.
2. **Czytnik rekordów i przeniesienie opisów.** Jednorazowy skrypt rozkłada duży JSON i spis paneli po rzeczach; po przeniesieniu znika lista wzorców.
3. **Ustawienia osobno.** `defaults/settings.json` trzyma tylko odstępstwa od wartości bazowej.
4. **Oceny przy rzeczach.** Wpisy rejestru o istniejących rzeczach przechodzą do ich rekordów; `sox ledger find` przeszukuje oba miejsca.
5. **Serwer decyduje.** Znikają wyjątki w stronie (podwójne wiersze, ręczne ukrywanie, bliźniacze przełączniki).
6. **Podział plików.** Strona: osobno style i moduły skryptu. Serwer: osobno katalog, stan, zapis, trasy.
7. **Przegląd** w osobnym kontekście względem tego dokumentu.

## 🧪 Kryteria akceptacji
1. Nowa reguła, skill, dodatek i panel pojawiają się na stronie po zmianie tylko w swoim miejscu (test tworzy każde w tymczasowym repo).
2. Usunięcie rzeczy wymaga usunięcia tylko jej; zostały osierocony wpis w ustawieniach zgłasza `sox check`.
3. `sox check` kończy się błędem z nazwą pliku i pola, gdy: brakuje pola, sekcja nie istnieje, id się powtarza, ocena nie ma powodu, ustawienie wskazuje nieznane id.
4. CI uruchamia `tests/` i `sox check` na Windows i Linux, wszystko zielone.
5. Po etapach 2-5 stan strony i wynik kompilacji są takie same jak w migawce (różnice tylko te opisane w commicie).
6. Zapis ze strony zmienia wyłącznie pliki ustawień.
7. W kodzie strony nie ma identyfikatorów konkretnych rzeczy (test).
8. Żaden fakt o rzeczy nie jest zapisany w dwóch miejscach.
9. Żaden test nie porównuje z opisami ani domyślnymi z prawdziwego repo.

## 🧱 Przypadki brzegowe
- Rzecz bez sekcji albo z nieznaną: strona pokazuje ją w „Other”, `sox check` zgłasza błąd.
- Prywatna paczka lub plik właściciela bez opisu: nazwa z pliku, sekcja „Other”, bez błędu.
- Zepsuty rekord: strona startuje, pokazuje który plik; nie zapisuje niczego do czasu naprawy.
- Stary `defaults/configurator.json` z niezapisanymi zmianami w chwili migracji: skrypt odmawia startu.
- Konfiguracja projektu wskazująca usunięte id: ignorowana z ostrzeżeniem, jak dziś.
- Blok opisu przy regule: nigdy nie trafia do skompilowanych plików dla Claude i Codex.

## 🔍 Weryfikacja
- `uv run --no-project --with pytest python -m pytest -q tests modules/tools/scripts/tests`
- `python core/sox check`
- porównanie z migawką po każdym etapie
- ręcznie: otworzyć konfigurator, przełączyć coś w każdej zakładce, zapisać, sprawdzić diff

## ⚠️ Ryzyka i założenia
- Duży diff w etapie 2; łagodzi go migawka i to, że etap nie zmienia zachowania.
- Równoległe sesje edytujące te same opisy w trakcie migracji: etap 2 robić, gdy żadna nie pracuje.
- Przyczyny czerwonych testów nie są jeszcze zbadane; etap 0 może okazać się większy.
- Założenie: `sox check` to nowe polecenie zbierające obecne walidatory, nie osobny drugi zestaw reguł.
- Założenie: hook gita nie jest instalowany; pilnują CI i `sox check`. Hook tylko za Twoją zgodą.
