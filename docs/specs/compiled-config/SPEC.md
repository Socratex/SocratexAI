---
type: spec
title: Compiled per projekt, jeden skill sox i konfigurator HTML
description: Konfiguracja projektu jako dane, kompilator do compiled/<projekt>, wstrzykiwanie hookiem zamiast ladowania wszystkiego, jeden skill sox z indeksem aliasow, konfigurator w przegladarce
updated: 2026-12-19
---

# Compiled per projekt, jeden skill sox i konfigurator HTML

## Cel
Sesja Claude dla projektu ładuje tylko instrukcje tego projektu, w postaci jednego skompilowanego pliku, a nie zestaw przekierowań na reguły całego SocratexAI. Projekty nie płacą kontekstem za siebie nawzajem. Stały koszt skilli spada do jednego skilla `sox`. Konfigurację ustawia się w przeglądarce, nie edycją plików.

## Poza zakresem
- Pluginy Claude (zostają jak są, ładują się zawsze).
- Zmiana treści samych reguł (RULES, STYLE, flow). Kompilator je tylko składa.
- Synchronizacja między maszynami.
- Codex (compiled dla Claude najpierw; Codex osobnym krokiem, jeśli pomiar się opłaci).
- Zmiana trybu storage repo/local ze specu `project-storage-mode` (zostaje, patrz Decyzje).

## Decyzje
1. Źródłem konfiguracji projektu jest JSON (`config.json` projektu) w miejscu wskazanym przez istniejący tryb storage (`repo` albo `local`). Powód: decyzja właściciela, nie mnożymy trybów i zespół może dzielić konfigurację w trybie repo.
2. `compiled/<projekt>/` leży zawsze poza repo projektu, w katalogu `SocratexAI/compiled/` (gitignorowany, w całości pochodny, do odtworzenia). Powód: nigdy nie trafia do gita, nikt go nie edytuje ręcznie.
3. `local/` zawiera tylko dane maszyny i wiedzę (PROJECT.md, DOMAIN.md, ścieżki). Konfiguracja (co jest włączone, wybory stylu, architektury, skilli) jest w config JSON, nie w `local/`.
4. Kompilator składa: warstwy rdzenia (RULES, STYLE, DIRECTIVES, flow) przefiltrowane przez config, grupę, wiedzę projektu i tabelę wyzwalaczy. Wynik to pełny tekst instrukcji, nie przekierowania.
5. Wstrzykiwanie: hook SessionStart czyta `compiled/<projekt>/` i podaje jako kontekst. Globalny `~/.claude/CLAUDE.md` kurczy się do stubu (kilka linii: gdzie jest rdzeń, `/sox`, zasady bezpieczeństwa, których nie wolno pominąć).
6. Kompilacja automatyczna przy starcie sesji: hook porównuje hash źródeł z zapisanym w `compiled/<projekt>/manifest.json` i przekompilowuje, gdy się różnią. Jawne `sox compile` zostaje do ręcznego użycia i testów.
7. Brak compiled albo błąd kompilacji: hook ładuje dotychczasowy `sox context` i podaje komunikat o awarii. Nigdy pusta sesja. Powód: bezpieczeństwo ma pierwszeństwo przed oszczędnością.
8. Jeden skill `sox` zastępuje pozostałe wpisy w `~/.claude/skills`. Czyta indeks akcji (`skills/INDEX` lub rejestr w `state/`), dopasowuje alias i wykonuje akcję. Dopasowanie: dokładny alias, potem tabela synonimów. Brak trafienia: komunikat z listą akcji dostępnych w tym projekcie, bez zgadywania.
9. Wyłączona w projekcie akcja nie jest widoczna dla `/sox` (komunikat "wyłączona w tym projekcie, włącz w `sox configure`").
10. Auto-wyzwalanie zostaje przez linie w compiled: dla każdej włączonej akcji z wyzwalaczem jedna linia "gdy X, uruchom `/sox <akcja>`". Nieużywane akcje nic nie kosztują.
11. Konfigurator: `sox configure` startuje mały serwer na 127.0.0.1 (losowy wolny port), otwiera przeglądarkę. Strona: rozwijane sekcje i podsekcje (global, grupa, projekt; style kodu, architektura, skille, reguły), tabele z checkboxami i selektorami. Zapis idzie do config JSON i od razu kompiluje. Serwer kończy się po zamknięciu strony albo po czasie bezczynności. Generowane pola pochodzą ze schematu, nie są pisane ręcznie.
12. Konfigurator pokazuje przy każdej opcji koszt w tokenach i sumę dla projektu.
13. Compiled globalny na maszynę: `compiled/_GLOBAL/CLAUDE.md` (RULES, STYLE, reguły Claude, profil, włączone rozszerzenia). Wczytywany przez `@import` w `~/.claude/CLAUDE.md`, nie przez hook. Powód: hook SessionStart ma limit kontekstu ok. 10 tys. znaków (zmierzone w fazie 1), natywny import go nie ma (do potwierdzenia testem). Compiled projektu zawiera tylko warstwy projektowe: grupa, wiedza projektu, odchylenia, wyzwalacze akcji.
14. Stub `~/.claude/CLAUDE.md` ma inline kilka linii Safety, żeby brak lub błąd importu `_GLOBAL` nie zdejmował zabezpieczeń. W fazie 1 powstaje i jest mierzony `_GLOBAL`; podmiana stubu to zmiana konfiguracji agenta, więc dopiero w fazie 4, po backupie i wyraźnej zgodzie właściciela.
15. Limit hooka: gdy compiled projektu przekracza ok. 9 tys. znaków, hook wstrzykuje skrót (bezpieczeństwo, routing, styl, lista plików), a pełny plik leży na dysku i jest czytany na żądanie. Projekty mieszczące się w limicie dostają pełny compiled. Treść reguł nie jest przycinana.
16. Źródła są modułowe: jednostką jest reguła z stabilnym id, tytułem, grupą (code style, architektura, workflow, bezpieczeństwo), flagą `required`, zależnościami i konfliktami. Konfiguracja wybiera id reguł, a do compiled wchodzi tylko ich treść. Format: markery id w istniejących plikach Markdown, migracja stopniowa plik po pliku (bez osobnego pliku na regułę). Powód: najmniejsza zmiana, czytelność dla człowieka, brak wielkiego przepisywania.
17. Kolejność prac (fazy): 1 kompilator + hook + pomiar tokenów przed i po (całe pliki, pomiar bazowy); 2 atomizacja źródeł i indeks reguł; 3 schemat config JSON (wybór id reguł) i migracja istniejących projektów; 3a dostarczanie compiled projektu przez `CLAUDE.local.md` (bez limitu hooka); 4 skill `sox` z indeksem i aliasami, usunięcie reszty z `~/.claude/skills`; 5 konfigurator HTML.
18. Dostarczanie compiled projektu (faza 3a, wynik testu w `LOADING.md`): `sox compile` tworzy w katalogu projektu dowiązanie `CLAUDE.local.md` do `compiled/<projekt>/CLAUDE.md` i ukrywa je lokalnie (`.git/info/exclude`, bez zmiany repo; dla katalogu bez `.git` inny, lokalny sposób ukrycia). Nie nadpisuje cudzego `CLAUDE.local.md`. Hook SessionStart zostaje do komunikatów, fallbacku i skrótu, gdy dowiązania nie ma. Zmiany źródeł działają od następnej sesji, więc kompilacja odpala się poza sesją (po zapisie konfiguracji, po commicie w SocratexAI). Powód: tylko pamięć wczytywana natywnie nie ma limitu ok. 10 tys. znaków hooka, a okrojone wybory reguł i tak go przekraczają.
19. Wydanie 4.0 (faza 6, po fazie 5): cała zmiana modułowości i compiled jest łączona w jeden commit, VERSION 4.0.0 (z 3.1.0), tag `v4.0` z nazwą wydania nazwa wydania: "SocratexAI 4.0 module" (decyzja właściciela, zmieniona z "modular"); tagi nazwane mają format `vX.Y-<nazwa>`, więc `v4.0` plus `v4.0-module`, opis w `docs/VERSIONS.md`. Powód: zmiana łamiąca sposób ładowania instrukcji w sesji, więc major. Do czasu wydania nic z tej serii nie jest pushowane, żeby squash dotyczył tylko lokalnych commitów. Squash (reset miękki do bazy sprzed fazy 1 i jeden commit) wymaga wyraźnej zgody właściciela w momencie wykonania; przed nim powstaje tag kopii zapasowej, a po nim zgodność drzewa z wersją sprzed squasha jest sprawdzana `git diff`. Test R4 porównuje z commitem `1f0a1fc`, który po squashu znika: przed squashem trzeba go przepiąć na stałą bazę (np. zapisane w repo kopie źródeł sprzed migracji albo tag kopii zapasowej). Każda faza ma własny commit i działa sama.

20. Przełączniki wizualnych pluginów Claude (faza 7, po wydaniu 4.0): osobna sekcja „Visual (machine-wide)” w konfiguratorze, w warstwie globalnej, poza wyborem reguł. Pokazuje, co jest włączone z rzeczy wizualnych: lot-map (mapa pracy), Flow z kropkami (`flow-panel`), pasek limitów (`usage-band`), stos paneli (`side-stack`), pasek zadań (`task-bar`), oraz inne wizualne, które inwentaryzacja znajdzie (rozszerzenia z kategorią statusline, `tui`). Źródło prawdy: sekcja `visual` w configu globalnym (boole per element, schemat jak reszta), stan faktyczny czytany z `~/.claude/settings.json` i `~/.config/side-stack/config.json`; UI pokazuje rozjazd między configiem a stanem faktycznym. Przełącznik tylko włącza lub wyłącza (`enabledPlugins`, wpis w `CLAUDE_CODE_PLUGIN_DIRS`, kolejność w side-stack), nigdy nie instaluje ani nie odinstalowuje (odwracalne, nic nie jest kasowane). Zapis przez konfigurator to działanie właściciela (zgoda), ale zmienia tylko dozwolone klucze z listy, robi automatyczny backup i pokazuje listę zmian przed zapisem; agent nie stosuje tej sekcji sam. Zależności: stos (side-stack) potrzebny tylko do ułożenia kilku paneli; wyłączenie lot-map usuwa też jego wpis `pluginConfigs` (`guardedHooks`), więc `sox install --check` nie zgłasza różnicy. Zmiany działają po restarcie aplikacji; UI to mówi. Powód: właściciel chce widzieć tylko wybrane elementy (np. same kropki Flow bez lot-map) bez ręcznej edycji `settings.json`.
21. Poziomy ładowania reguł (faza 8, po weryfikacji 4.0 względem 3.1, `VERIFICATION-4.0.md` (kept in local/archive, it names real client projects)): każda reguła ma poziom `always` (pełny tekst w compiled), `on-demand` (w compiled tylko linia indeksu: id, tytuł, kiedy czytać, ścieżka do pliku z treścią reguły; pełna treść leży na dysku w `compiled/<projekt>/rules/` i model czyta ją, gdy warunek zachodzi) albo `off`. Powód: weryfikacja pokazała, że domyślne „wszystko always” kosztuje więcej kontekstu niż 3.1 (Stork: +22,5 tys. tokenów na sesję), bo 3.1 ładowało na stałe tylko ok. 17,6 tys. znaków, a resztę model czytał na żądanie. Reguły `required` są zawsze `always`. Domyślne poziomy odtwarzają zachowanie 3.1: rdzeń, styl i routing `always`; preferencje (CODE-STYLE, COMMITS) z `load_when` jako `on-demand` z tym warunkiem; reguły grup, DOMAIN i DEVIATIONS `on-demand`; PROJECT.md (fakty projektu) `always`. Indeks `on-demand` korzysta z wierszy DIRECTIVES („co zamierzasz zrobić, który dokument reguł obowiązuje”), więc te wiersze (w tym przegląd bezpieczeństwa i etap review, które zniknęły z tekstu sesji) wracają do compiled. Konfigurator ma wybór `always / on-demand / off` per reguła, grupa i warstwa. Budżet: domyślnie zawsze ładowany kontekst (`_GLOBAL` + część projektowa `always`) nie przekracza zawsze ładowanego kontekstu 3.1 dla tego samego projektu, mierzone tą samą metodą; koszt w tokenach tam, gdzie da się zmierzyć, a nie tylko znaki / 4. Wyzwalacze akcji: `memory-review` dostaje linię wyzwalacza; `gpt-share-read` pozostaje wyłączona.

## Kryteria akceptacji
Faza 1 (kompilator i hook)
1. `sox compile --project <ścieżka>` tworzy `compiled/<projekt>/CLAUDE.md` i `manifest.json` z hashem źródeł.
2. Drugie wywołanie bez zmian źródeł nie zapisuje nic (idempotentne).
3. Hook SessionStart w projekcie z compiled wstrzykuje zawartość compiled i nie ładuje reguł innych projektów.
4. Zmiana jednego źródła (np. reguły grupy) powoduje przekompilowanie przy następnym starcie sesji.
5. Brak compiled lub błąd: hook używa `sox context` i wypisuje komunikat; sesja startuje.
6. Raport tokenów: `sox compile --measure` podaje rozmiar przed (obecny zestaw) i po (compiled) dla każdego projektu z `local/projects`.
7. `compiled/` jest w `.gitignore`.
7a. `sox compile --global` tworzy `compiled/_GLOBAL/CLAUDE.md` z manifestem i hashem źródeł; idempotentne jak compiled projektu.
7b. Test na prawdziwym `claude -p` potwierdza, że `@import` pliku większego niż 10 tys. znaków dociera do modelu w całości (inaczej decyzja 13 wraca do przeglądu).
7c. Skompilowany projekt nie zawiera treści `_GLOBAL` (brak duplikacji); `--measure` podaje osobno rozmiar `_GLOBAL` i części projektowej.
7d. Gdy część projektowa przekracza ok. 9 tys. znaków, hook podaje skrót, a pełny plik jest na dysku; test z projektem poniżej i powyżej limitu.
Faza 2 (atomizacja źródeł)
R1. Reguły w źródłach (RULES, STYLE, preferencje, reguły grup) mają markery id w istniejących plikach Markdown (`<!-- rule: <grupa>.<nazwa> -->`) i frontmatter/indeks z polami: id, tytuł, grupa, `required`, zależności, konflikty.
R2. `sox rules index` buduje indeks reguł (JSON, w `state/` lub `compiled/`) i waliduje: unikalne id, brak osieroconych zależności, brak reguł bez grupy; błąd kończy się kodem różnym od 0.
R3. Reguły `required` (Safety, rdzeń routingu) nie mogą być pominięte przez żadną konfigurację; kompilator odrzuca taką konfigurację.
R4. Kompilator składa compiled z listy id; zestaw domyślny (wszystkie reguły) odtwarza treść dzisiejszego zestawu bez utraty i bez duplikatów (test porównujący zbiór zdań/sekcji).
R5. `sox compile --measure` podaje koszt w tokenach per reguła i per grupa.
R6. Treść spoza markerów (wstępy, komentarze) nie wchodzi do compiled, chyba że oznaczona jako wspólna.
Faza 3 (konfiguracja)
8. Schemat JSON opisuje sekcje, pola, typy (checkbox, select) i domyślne wartości; walidacja odrzuca nieznane pola z czytelnym błędem.
9. Projekt bez config JSON kompiluje się na domyślnych wartościach i daje wynik równoważny dzisiejszemu `sox context`.
10. Migracja istniejących projektów z `local/projects/*` nie traci żadnej reguły (raport różnic: pusty albo świadomie zatwierdzony).
Faza 3a (dostarczanie compiled)
D1. Weryfikacja w aplikacji desktopowej: w nowej sesji w projekcie z `CLAUDE.local.md` zawartość compiled ponad 10 tys. znaków jest widoczna w kontekście (`/context` albo znaczniki testowe); wynik zapisany w `LOADING.md`. Jeśli nie działa, faza zatrzymuje się i wraca do właściciela.
D2. `sox compile --project` tworzy dowiązanie `CLAUDE.local.md` i wpis w `.git/info/exclude`; powtórzenie niczego nie zmienia (idempotentne).
D3. Istniejący `CLAUDE.local.md`, który nie jest dowiązaniem do compiled, nie jest nadpisywany: ostrzeżenie i brak zmiany.
D4. Projekt bez `.git` dostaje działający sposób ukrycia pliku lub wyraźny komunikat z decyzją dla właściciela.
D5. Hook: gdy dowiązanie istnieje i wskazuje na aktualny compiled, nie duplikuje treści (podaje tylko komunikat); gdy go nie ma, działa jak dotąd (pełny compiled do limitu albo skrót).
D6. `sox compile --clean --project` usuwa dowiązanie i wpis w `.git/info/exclude` utworzone przez kompilator, nic więcej.
D7. Test: dowiązanie wskazuje na `compiled/<projekt>/CLAUDE.md`, a `git status` projektu pozostaje czysty.
Faza 4 (skill sox)
11. W `~/.claude/skills` zostaje tylko wpis `sox`; pozostałe skille są w rejestrze akcji.
12. `/sox spec`, `/sox jira export` i alias w języku polskim ("exportuj jirę") uruchamiają właściwą akcję.
13. Nieznany alias daje komunikat z listą akcji projektu i kodem wyjścia różnym od 0.
14. Akcja wyłączona w config daje komunikat wyłączenia, nie uruchamia się.
15. Compiled zawiera linię wyzwalacza tylko dla akcji włączonych w projekcie.
Faza 5 (konfigurator)
16. `sox configure` w katalogu projektu otwiera stronę z bieżącym stanem config.
17. Zmiana checkboxa zapisuje JSON i przekompilowuje; kolejna sesja widzi zmianę.
18. Serwer nasłuchuje tylko na 127.0.0.1 i kończy się po zamknięciu strony lub bezczynności.
19. Suma tokenów na stronie zgadza się z `sox compile --measure` (różnica do 5 proc.).

Faza 7 (przełączniki wizualne)
V1. Inwentaryzacja elementów wizualnych jako dane (id, tytuł, rodzaj: plugin/mod/env/ustawienie, klucz w `settings.json`, zależności, opis); `sox visual list` pokazuje je ze stanem faktycznym (on/off/niezainstalowany).
V2. Sekcja „Visual (machine-wide)” w konfiguratorze: tabela z przełącznikami, stanem faktycznym, rozjazdem i opisem; wymaga restartu to widoczne.
V3. `sox visual apply` (wołane przez UI po zapisie) zmienia wyłącznie dozwolone klucze: `enabledPlugins` dla znanych elementów, wpis flow-panel w `CLAUDE_CODE_PLUGIN_DIRS`, kolejność w `~/.config/side-stack/config.json`, `pluginConfigs` lot-map; inne klucze `settings.json` pozostają bajt w bajt (test na kopii).
V4. Przed zmianą automatyczny backup (`modules/tools/scripts/backup.py`) i wyświetlona lista zmian; bez potwierdzenia w UI nic się nie zapisuje; ścieżek nie podaje klient.
V5. Wyłączenie lot-map: `enabledPlugins` lot-map false, brak wpisu `pluginConfigs` lot-map, Flow zostaje; `sox install --plan` nie zgłasza różnicy w tych kluczach.
V6. `sox install` (pełny i `--only`) nie cofa przełączników: szanuje `visual` z configu.
V7. Przełączenie z powrotem na on przywraca stan sprzed (idempotentnie), bez instalowania czegokolwiek; brakujący plugin jest oznaczony „niezainstalowany” z podaniem komendy instalacji, bez wykonywania jej.
V8. Testy w `tests/` (inwentaryzacja, apply na kopii settings, zakres kluczy, backup, idempotencja, API konfiguratora: zły token i próba klucza spoza listy odrzucone).
Faza 8 (poziomy ładowania)
L1. Schemat i kompilator: poziom `always|on-demand|off` per reguła (z domyślnym wg decyzji 21); reguły `required` nie schodzą poniżej `always`; `compile.rules` rozszerzone tak, by stary config (include/exclude) nadal działał.
L2. `on-demand`: compiled ma jedną linię indeksu na regułę (id, tytuł, kiedy, ścieżka), pełna treść w `compiled/<projekt>/rules/<id>.md` (lub równoważnie); test sprawdza, że treść pliku jest identyczna z regułą źródłową.
L3. Wiersze DIRECTIVES (w tym przegląd bezpieczeństwa i etap review) są w compiled; test porównuje z `defaults/DIRECTIVES.json`.
L4. Domyślny zawsze ładowany kontekst każdego projektu z `local/projects` jest nie większy niż w 3.1 (3.1 mierzone jako: pliki importowane przez stub 3.1 plus wynik hooka 3.1 dla projektu); raport w `MEASUREMENTS.md`: tabela 3.1 vs 4.0 dla wszystkich projektów, z zaznaczeniem, co zmierzone, a co oszacowane; zmierz stosunek znaków na token na próbce.
L5. Konfigurator: wybór `always / on-demand / off` per reguła, grupa i warstwa, ze wskaźnikiem kosztu „zawsze” i „na żądanie” osobno.
L6. `load_when` preferencji (CODE-STYLE, COMMITS) działa jako warunek `on-demand`; `memory-review` ma wyzwalacz.
L7. Test ledgera `tests/test_extensions.py::test_ledger_links_point_at_entries_with_the_same_status` przechodzi: ustal na podstawie historii commita `217b06d`, czy status ponytail ma być `adopted` (ledger) czy `recommended` (manifest), i dopasuj manifest albo ledger; nie zmieniaj testu.
L8. Prawdziwy `claude -p`: model w projekcie z indeksem `on-demand` potrafi dotrzeć do treści reguły po id (czyta plik), a treść reguł `on-demand` nie jest w kontekście sesji.

## Przypadki brzegowe
- Projekt bez wpisu w `local/projects`: hook używa globalnego fallbacku i sugeruje `sox project init`.
- Konflikt klucza projektu i ścieżki (jak teraz przy Stork): kompilator kończy się błędem z tym samym opisem co `sox context`; hook przechodzi na fallback.
- Config w trybie repo ma nowszy schemat niż kompilator: błąd z numerem wersji i fallback, bez częściowej kompilacji.
- Dwie sesje startują naraz: kompilacja zapisuje przez plik tymczasowy i rename, żadna sesja nie widzi pół pliku.
- Zmiana źródeł w trakcie sesji: obecna sesja nie przeładowuje; nowa dostaje nowe compiled.
- Reguła bezpieczeństwa wyłączona w config: kompilator ją pomija i odrzuca konfigurację (reguły Safety nie są opcjonalne).
- Brak `compiled/_GLOBAL` albo błąd importu: sesja działa na inline Safety ze stubu; `sox compile --global` naprawia. Hook ostrzega o braku `_GLOBAL`.
- Zmiana źródła globalnego (RULES, STYLE): przekompilowuje `_GLOBAL`, a projekty nie wymagają rekompilacji, bo go nie zawierają.
- Alias pasuje do dwóch akcji: komunikat z wyborem, bez uruchamiania.
- Port serwera zajęty: wybór innego wolnego portu.

## Weryfikacja
- Testy jednostkowe kompilatora, hashowania, dopasowania aliasów i walidacji schematu w `tests/` (uruchamiane `sox test`).
- Test integracyjny hooka: katalog tymczasowy z projektem, sprawdzenie wstrzykniętego kontekstu, brak compiled, błąd kompilacji.
- Pomiar tokenów: `sox compile --measure` dla wszystkich projektów; cel fazy 1 to udokumentowany wynik w `docs/specs/compiled-config/MEASUREMENTS.md`. Hipoteza (do sprawdzenia, nie założenie): compiled jest wyraźnie mniejszy od dzisiejszego zestawu dla projektów, które nie używają grupy.
- Faza 5 ręcznie: `sox configure`, przełączenie opcji, nowa sesja, sprawdzenie compiled.
- Po implementacji przegląd `reviewer` względem tego specu.

## Ryzyka i założenia
- Założenie: Claude Code pozwala hookowi SessionStart podać kontekst o rozmiarze compiled (obecny hook już podaje listę plików). Do sprawdzenia w fazie 1 przed dalszą pracą.
- Ryzyko: sztywny stub w globalnym CLAUDE.md może pominąć regułę potrzebną w projekcie bez compiled. Łagodzenie: fallback z decyzji 7.
- Ryzyko: po usunięciu skilli rośnie zależność od jakości tabeli aliasów. Łagodzenie: komunikat z listą akcji i test aliasów.
- Ryzyko: kolizja ze starym specem `project-storage-mode` (config w repo vs compiled poza). Rozwiązanie: tryb storage dotyczy tylko źródła; compiled zawsze poza repo.
- Założenie: grupy (np. plan-com) zostają warstwą źródeł; kompilator dziedziczy przez `extends` jak dziś.
- Konfiguracja projektu to źródło: w trybie `local` wymaga backupu (`sox backup`), compiled nie.
- Ryzyko fazy 2: zgubienie reguły przy rozbiciu źródeł lub zmiana jej sensu. Łagodzenie: test odtwarzający dzisiejszą treść (R4) i przegląd `reviewer` względem specu.
- Ryzyko: reguły zależą od siebie kontekstowo (np. styl odpowiedzi odwołuje się do profilu). Łagodzenie: pole zależności i walidacja indeksu (R2).
