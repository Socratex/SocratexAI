---
type: spec
title: Flow - pipeline pracy agenta z konfiguracją per projekt
description: Sekcja Flow w configuratorze - 20 kroków od Documentation inject do Summary, pliki INTENTION, SPEC, PLAN, SUMMARY, każdy krok wyłączalny, polityka zapisu plików i kanały dokumentacji per projekt.
updated: 2026-12-20
---

# 🧭 Flow (pipeline pracy agenta)

## 🎯 Cel
- Jedno, konfigurowalne flow zastępuje skill `staged-delivery` i regułę `core.offer-staged-delivery`.
- Intencja właściciela przechodzi przez pliki INTENTION, SPEC, PLAN i kończy się SUMMARY; implementacja zaczyna się dopiero od zaakceptowanego PLAN-u.
- Configurator ma sekcję Flow: master switch, każdy krok osobno wyłączalny, ustawienia per projekt (gdzie leżą pliki, jakie są kanały dokumentacji, co z małymi zadaniami).
- Do sekcji Flow trafiają też reguły "jak AI działa ogólnie" (dziś rozrzucone po Workflow, Thinking i core).

## 🚫 Poza zakresem
- Zmiana `defaults/flow.json` (tabela warunkowa socratex-flow/v1) i jej walidatora. Zostaje jak jest; patrz Ryzyka.
- Zmiany sekcji Communication i Code poza przeniesieniem wskazanych reguł.
- Nowy silnik uruchamiania kroków. Kroki są regułami czytanymi przez agenta, nie kodem wykonującym pipeline.
- Automatyczne wykrywanie kanałów dokumentacji przez nowy indeksator (tryb `auto` to instrukcja dla agenta).
- Zmiany trybów `storage.mode` (repo, local); Flow tylko z nich korzysta.

## 🧱 Decyzje
1. **Kroki to atomy reguł.** Każdy krok to reguła `switch` z `requires=flow.master` w nowym pliku `defaults/rules/FLOW-PIPELINE.md` (ładowanym przez preferencję `flow`); kompilator wyłącza regułę, której `requires` wskazuje regułę wyłączoną; kroki są domyślnie `on-demand` (indeks w CLAUDE.md, pełny tekst w `compiled/<projekt>/rules/<id>.md`, czytany przy kroku), a master jest domyślnie `off`; master to reguła `flow.master` (domyślnie wyłączona). Powód: przełączniki, warstwy (domyślne, machine, grupa, projekt), `requires` i konfigurator już to obsługują, nic nowego do budowy.
2. **Lista kroków (20).** Kroki 1-5 raz na intencję, 6-19 osobno na każde zadanie, 20 raz na intencję:
   1. Documentation inject (kanały projektu + krótkie info o projekcie)
   2. Translator (przepisuje słowa operatora na precyzyjny brief, pokazuje do potwierdzenia)
   3. PRE-INTENTION survey (tyle pytań, ile trzeba; przy dużej liczbie albo słabej intencji sekcjami)
   4. INTENTION file (plik + summary w chacie)
   5. Task split (tylko gdy intencja to kilka zadań)
   6. Design checks (patrz decyzja 3)
   7. PRE-SPEC survey (agent proponuje SPEC, robi summary, kolejna ankieta aż do pełnej akceptacji)
   8. SPEC file (plik + summary w chacie)
   9. PRE-PLAN survey
   10. PLAN file (plik + summary w chacie; testy spisane najpierw, TDD)
   11. Swarm check (graf zależności; niezależne kroki równolegle do osobnych agentów)
   12. Implementation (testy najpierw, jeden commit na fazę)
   13. Testy automatyczne + narzędzia statyczne
   14. Testy manualne (AI robi check, właściciel przeklikuje sam)
   15. Review checks (patrz decyzja 4)
   16. Testy akceptacyjne ze SPEC-u
   17. Odhaczanie kryteriów SPEC-u (dowód przy każdym)
   18. Post-implementation review (kod + funkcjonalny, długie QA)
   19. Documentation update
   20. Summary file (która intencja, jak zrealizowana, gdzie dowód)
3. **Design checks (krok 6), checkboxy:** borrowed > invented; ROI better version now; refactor (poprawianie zepsutego dookoła); research gate (czy przy okazji ulepszyć narzędzia i skrypty); performance (krótki research klasycznych spadków wydajności i ich omijanie); careful (uwaga na produkcję i odpalanie komend).
4. **Review checks (krok 15), checkboxy:** security; performance; parytet z regułami architektury; parytet z regułami stylu. Domyślnie security tylko dla projektów biznesowych (auth, płatności, input).
5. **Wyłączanie.** Master off = nic z Flow się nie dzieje. Master on = każdy krok i każdy checkbox z decyzji 3 i 4 wyłączalny. Wyłączony krok plikowy (4, 8, 10, 20) oznacza, że następny krok czyta z rozmowy; configurator pokazuje to ostrzeżeniem.
6. **Małe zadania.** Ustawienie `flow.small_tasks`: `skip` (domyślne, Flow pomija małe zadania), `ask` (agent pyta raz), `run` (pełne Flow), `lite` (tylko kroki 10, 12, 13). Niezależnie od ustawienia właściciel może poprosić o Flow wprost (`/sox flow`).
7. **Polityka zapisu plików per projekt.** Plik `flow-files.json` w danych projektu (`.socratex-ai/` w trybie repo, `local/projects/<nazwa>/` w trybie local). Dla każdego rodzaju (`intention` i `summary` w `_intentions/`, `task-intention`, `spec`, `plan` w folderze zadania) pole `where`: `repo`, `local` albo `none` (nie zapisuj), plus `path` (szablon) i `commit` (`yes`, `no`, `ask`). Brak pliku = wszystko `repo` w `docs/tasks/<y-m-d>_<nazwa>/`.
8. **Układ plików (decyzja właściciela).** Domyślnie `docs/tasks/`: folder `_intentions/` na początku, potem foldery zadań `y-m-d_nazwa`. Każdy folder zadania ma `INTENTION.md` (intencja jednostkowa, którą zadanie realizuje), `SPEC.md`, `PLAN.md`. W `_intentions/<y-m-d_nazwa>/` leży każda intencja (`INTENTION.md`) i jej `SUMMARY.md`. Intencja rozbita na kilka zadań jest w `_intentions/` grupowa i wymienia zadania, w których jest realizowana (sekcja `## Tasks`); w folderze każdego zadania leży jego jednostkowa intencja z odwołaniem do grupowej (`parent:`).
9. **Kanały dokumentacji.** Ustawienie `flow.doc_channels`: `configured` (kanały z pliku `doc-channels.json` w danych projektu: nazwa, rodzaj `skill` | `folder` | `command`, odwołanie, tryb `read` | `write` | `both`) albo `auto` (agent sam szuka). Kroki 1 i 19 używają tych samych kanałów. `configured` bez wpisów = krok pomijany z notatką.
10. **Zastąpienie starego.** Usuwam skill `staged-delivery`, jego wpis w `defaults/actions.json` i regułę `core.offer-staged-delivery` (z `load-levels.json`, `features.json`); alias `staged-delivery` wskazuje nową akcję `flow`.
11. **Sekcja Flow w configuratorze.** Nowy główny feature `flow` w `defaults/features.json` z gałęziami: tryb (master, małe zadania), wejście (1-5), design checks, budowa (7-12), weryfikacja (13-18), zamknięcie (19-20), pliki, kanały dokumentacji, ogólne zachowanie AI. Do "ogólne zachowanie AI" przenoszę przez `map` reguły: `core.ambiguity`, `core.doing-the-work`, `core.context-economy` i wpisy dziś w `workflow.start`.

## ✅ Kryteria akceptacji
1. `defaults/rules/FLOW-PIPELINE.md` zawiera regułę `flow.master` i reguły `switch` z `requires=flow.master` dla kroków (krok 6 reprezentują jego 6 checkboxów, krok 15 jego 4); `sox rules index` je listuje bez błędów.
2. Z `flow.master` wyłączonym skompilowany CLAUDE.md projektu nie zawiera tekstu żadnego kroku.
3. Z `flow.master` włączonym kompilacja zawiera kroki w kolejności 1-20; wyłączenie jednego kroku w configu projektu usuwa tylko jego tekst.
4. Każdy checkbox z decyzji 3 i 4 to osobna reguła `switch`; wyłączenie jednego nie zmienia pozostałych.
5. `flow.small_tasks` przyjmuje dokładnie `skip`, `ask`, `run`, `lite`; zła wartość odrzucona przez schemat; skompilowany tekst odpowiada wybranej wartości.
6. `flow.doc_channels` przyjmuje `configured` i `auto`; `doc-channels.json` jest walidowany schematem (nazwa, rodzaj, odwołanie, tryb).
7. `flow-files.json` jest walidowany schematem; narzędzie `core/` (`sox flow paths`) rozwiązuje docelową ścieżkę pliku dla rodzaju (`intention`, `task-intention`, `spec`, `plan`, `summary`) w obu trybach `storage.mode`; `where: none` daje wynik "nie zapisuj".
8. Brak `flow-files.json` daje ścieżki: `docs/tasks/<y-m-d>_<nazwa>/{INTENTION,SPEC,PLAN}.md` dla zadania, `docs/tasks/_intentions/<y-m-d>_<nazwa>/{INTENTION,SUMMARY}.md` dla intencji; intencja grupowa wymienia zadania, a folder każdego zadania ma intencję jednostkową z `parent:`.
9. Skill `staged-delivery`, jego wpis w `actions.json` i reguła `core.offer-staged-delivery` nie istnieją; `/sox staged-delivery` rozwiązuje się do `flow`; `sox rules index` i testy nie odwołują się do starych ids.
10. Nowa akcja `flow` ma plik instrukcji z procedurą każdego kroku, w tym Translatora, Task split, Swarm check i zasady "survey: tyle pytań ile trzeba, sekcjami przy dużej liczbie".
11. Configurator pokazuje sekcję Flow z drzewem checkboxów (master, kroki, checkboxy design i review checks), selektorami `small_tasks` i `doc_channels`, edytorem `flow-files.json` i `doc-channels.json`; zapis zmienia dokładnie te pliki i klucze.
12. Wyłączenie kroku plikowego (4, 8, 10, 20) pokazuje w configuratorze ostrzeżenie o czytaniu z rozmowy.
13. Reguły przeniesione do gałęzi "ogólne zachowanie AI" nie występują już w Workflow ani Thinking; liczba reguł w `features.json` map bez fallbacku nie spada.
14. Ustawienia Flow w projekcie nadpisują te z warstw wyższych (test z dwoma warstwami).
15. Wszystkie dotychczasowe testy (`tests/`) przechodzą, plus nowe testy dla punktów 1-9 i 14.

## ⚠️ Przypadki brzegowe
- `flow-files.json` wskazuje `where: local`, a projekt jest w trybie repo: plik idzie do folderu lokalnego projektu ze ścieżką z szablonu (domyślnie `docs/tasks/...`), repo czyste.
- `where: none` dla SPEC: krok 8 daje tylko summary w chacie, kroki 9-10 czytają SPEC z rozmowy; ostrzeżenie jak w kryterium 12.
- Kolizja nazwy folderu (ten sam dzień, ta sama nazwa): przyrostek `-2`, nigdy nadpisanie.
- Intencja z jednym zadaniem: Task split pomijany; intencja leży w `_intentions/` (wymienia to jedno zadanie), a jednostkowa INTENTION w folderze zadania obok SPEC i PLAN.
- `doc_channels: configured`, brak pliku: krok 1 i 19 pomijane z jednym zdaniem w raporcie, nie błąd.
- Włączony Flow, wyłączone wszystkie kroki: kompilacja bez błędu, agent pracuje jak bez Flow.
- Rozbieżność z `flow.json` (krok `spec`, `plan`, `plan_check` odpalają równolegle z Flow): Flow ma pierwszeństwo, reguła master to zapisuje jednym zdaniem.

## 🔬 Weryfikacja
- `python -m pytest tests/test_rules.py tests/test_features.py tests/test_configurator.py tests/test_compiler.py tests/test_actions.py` plus nowe `tests/test_flow_pipeline.py`.
- `sox rules index`, `sox compile --project <SocratexAI>` z master on i off; porównanie wyniku (kryteria 2, 3).
- `sox flow paths` (nowe narzędzie rozwiązywania ścieżek) w obu trybach storage na projektach testowych.
- Ręcznie: `sox configure`, sekcja Flow: przełączenie master, kroku, checkboxa, selektorów; zapis; sprawdzenie plików config.
- Ręcznie: jedno realne małe i jedno duże zadanie z włączonym Flow (functional review).

## 🪜 Fazy
1. **Model danych i reguły.** `defaults/rules/FLOW-PIPELINE.md` (kroki + checkboxy + master) i preferencja `defaults/preferences/flow/flow.json`, schematy `flow-files.json`, `doc-channels.json`, klucze `flow.small_tasks` i `flow.doc_channels` w `config.schema.json`. Nie rusza configuratora ani skilli.
2. **Rozwiązywanie ścieżek i kanałów.** Narzędzie w `core/` (ścieżki plików z polityki, domyślne `docs/tasks/`, tryby storage; odczyt kanałów). Reużywa resolvera trybu storage.
3. **Skill `flow` i zastąpienie starego.** Plik instrukcji, wpis w `actions.json`, usunięcie `staged-delivery` i `core.offer-staged-delivery`, aliasy. Nie rusza `flow.json`.
4. **Configurator.** Gałąź `flow` w `features.json`, mapowanie przeniesionych reguł, UI (drzewo checkboxów, selektory, edytory plików, ostrzeżenia).
5. **Testy i domknięcie.** `tests/test_flow_pipeline.py`, uzupełnienie istniejących testów, aktualizacja `INDEX.json` i dokumentacji (`docs/FLOW.md`), pomiar rozmiaru kompilacji (nie przekracza budżetu z `compiled-config/MEASUREMENTS.md`).

## 🧯 Ryzyka i założenia
- Układ folderów z decyzji 8 zatwierdził właściciel.
- Ryzyko: dwa źródła prawdy (`defaults/flow.json` i Flow). Mitygacja: Flow ma pierwszeństwo przy włączonym master (jedno zdanie w regule), `flow.json` bez zmian.
- Ryzyko: reguły `switch` są dziś tylko on/off, a `small_tasks` i `doc_channels` to wybory z listy; wymagają osobnych kluczy w configu i kontrolek w UI (faza 1 i 4).
- Ryzyko: przeniesienie reguł między gałęziami zmienia układ strony; testy `test_features.py` muszą to pokryć.
- Pomiar (faza 5): master on + wszystkie kroki to ok. 3,7 tys. znaków części projektu (limit hooka 9000); kroki są `on-demand`, w UI przełącznik on/off, "on" przywraca domyślny poziom reguły.
- Założenie: język plików INTENTION, SPEC, PLAN, SUMMARY to język dokumentacji z `local/profile.md` (polski).
