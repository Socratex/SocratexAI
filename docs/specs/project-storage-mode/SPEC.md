---
type: spec
title: Tryb przechowywania danych AI projektu (repo albo local)
description: Dane AI projektu leżą domyślnie w repo projektu (.socratex-ai), opcjonalnie poza repo w SocratexAI/local/projects; wybór przy init, migracja istniejących projektów
updated: 2026-11-30
---

# Tryb przechowywania danych AI projektu

## Cel
SocratexAI ma własne wytyczne, skrypty i reguły (w SocratexAI). Wiedza i nadpisania per projekt (to, co dziś leży w `SocratexAI/local/projects/<nazwa>/`) mogą leżeć w jednym z dwóch miejsc: w repo projektu (domyślnie, synchronizują się razem z repo) albo lokalnie poza repo, w `SocratexAI/local/projects/<nazwa>/` (nic nie trafia do repo). SocratexAI nie zna powodu wyboru.

## Poza zakresem
- Synchronizacja `SocratexAI/local` między maszynami (tryb `local` to dane jednej maszyny).
- Zmiana `.socratex/` (config.json, flow.json) i `.ai/guard.json` w repo: zostają jak dziś (założenie, patrz Ryzyka).
- Zmiany w samym rdzeniu SocratexAI (`defaults/`, `core/`), poza kodem rozwiązywania ścieżek projektu.

## Decyzje
1. Dwa tryby: `repo` (domyślny) i `local`. Powód: dane w repo synchronizują się przez git; tryb local nic nie zmienia w repo.
2. Folder w repo nazywa się `.socratex-ai` (nie `.ai`). Powód: decyzja właściciela, jednoznaczna nazwa.
3. Zawartość `.socratex-ai/` to lustro `local/projects/<nazwa>/`: PROJECT.md, DOMAIN.md, DEVIATIONS.md, config.json, flow.json, rules/ i inne nadpisania projektu. Powód: projekt dalej używa SocratexAI, w trybie `repo` tylko jego dane lokalne leżą w repo.
4. `local/projects/<nazwa>/project.json` zostaje zawsze po stronie maszyny: ścieżka repo, grupa, `storage.mode`. Powód: ścieżka różni się na PC i laptopie, więc wskaźnik nie może być w repo.
5. Wybór trybu: flaga `--storage repo|local` w `sox project init` jest wymagana. Bez niej komenda kończy się błędem z opisem obu trybów, więc agent pyta właściciela (AskUserQuestion) i podaje wybór. Powód: nie wolno przez przypadek wrzucić danych AI do repo, w którym nie mają być commitowane.
6. Migracja: `sox project migrate <projekt> --to repo|local` (dry-run domyślnie, `--write` wykonuje). Pierwszy test: pierwszy prawdziwy projekt.
7. `local` nie jest synchronizowany. Powód: to dane jednej maszyny.

## Kryteria akceptacji
1. `sox project init <ścieżka>` bez `--storage` kończy się błędem i nic nie zapisuje.
2. `--storage repo --write` tworzy `<repo>/.socratex-ai/` z szablonami oraz `local/projects/<nazwa>/project.json` z `storage.mode=repo`; nie tworzy tam innych plików danych.
3. `--storage local --write` nie dotyka repo projektu; wszystkie dane w `local/projects/<nazwa>/`.
4. `sox context --project <repo>` daje tę samą listę plików i kolejność w obu trybach (ścieżki wskazują właściwy folder).
5. Warstwy konfiguracji (project-private config, flow, rules) czytają z folderu zgodnego z `storage.mode`.
6. `sox project migrate --to repo` przenosi dane do `.socratex-ai`, aktualizuje `project.json`, a dry-run niczego nie zmienia. `--to local` działa w drugą stronę.
7. Po migracji `sox context` daje ten sam wynik treści co przed (porównanie listy i hashy plików).
8. W trybie `local` repo projektu nie zawiera `.socratex-ai/` i `git status` repo jest czysty po init.
9. Testy w `tests/test_knowledge.py`, `test_project_check.py`, `test_paths.py` przechodzą, plus nowe testy dla obu trybów i migracji.
10. `sox project check` rozpoznaje oba tryby bez fałszywych ostrzeżeń.
11. Guard (`claude/hooks/guard.py`) i backup respektują `.socratex-ai/` w trybie `repo`.

## Przypadki brzegowe
- Brak `project.json` dla repo z `.socratex-ai/` (świeży klon na laptopie): `sox project adopt` odtwarza wskaźnik (ścieżka z bieżącego położenia) i tryb `repo`.
- `.socratex-ai/` istnieje, a `project.json` mówi `local`: błąd z opisem rozbieżności, nic nie jest zgadywane.
- Migracja przerwana w połowie: najpierw kopia, `project.json` zmieniany na końcu, stare dane usuwane dopiero po weryfikacji hashy.
- Dwa projekty o tej samej nazwie klucza: zachowanie jak dziś (kolizja kluczy, błąd).
- Repo bez możliwości zmiany `.gitignore`: tryb `local` nie wymaga żadnego pliku w repo.

## Weryfikacja
- `python -m pytest tests/test_knowledge.py tests/test_project_check.py tests/test_paths.py` (plus nowy `tests/test_storage_mode.py`).
- Ręcznie: `sox project init <tmp repo> --storage repo`, potem `--storage local`, potem `sox project migrate` w obie strony; `sox context --project` przed i po.
- Test na prawdziwym projekcie: pierwszy prawdziwy projekt (dry-run, potem `--write`, `sox context`, `git status` repo).

## Ryzyka i założenia
- Założenie: `.socratex/` (config/flow w repo) i `.ai/guard.json` zostają bez zmian. Do potwierdzenia, czy `.socratex/` ma się scalić z `.socratex-ai/`.
- Ryzyko: `rules/` i `flow` są czytane w `core/core.py` poza `knowledge_dir()`, trzeba je podpiąć pod ten sam resolver (około 25 miejsc `local/projects`).
- Ryzyko: Projekt może mieć `risk_rules` wskazujące `SocratexAI/RISK-RULES.json` w repo; migracja musi zachować ścieżki względne lub zaktualizować wskaźnik.
- Tryb `knowledge.mode` z `repo|external` już istnieje w `core/knowledge.py`; nowy `storage.mode` ma go zastąpić lub objąć (do ustalenia przy implementacji, bez łamania istniejących testów).
- Zmiana nazwy folderu z `.ai` na `.socratex-ai` dotyczy tylko nowych danych projektu, nie `.ai/guard.json`.
