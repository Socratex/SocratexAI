---
type: doc
title: Rejestr aktualizacji (actions)
description: Rejestr działań po aktualizacji SocratexAI - co jest do zrobienia i co zrobione, osobno dla każdego projektu i urządzenia.
updated: 2026-12-06
---

# 🔄 Rejestr aktualizacji

## 🎯 Po co
- Zmiana w SocratexAI czasem wymaga kroku w każdym projekcie (np. ustawienie folderu pamięci).
- Rejestr pamięta, które kroki są zrobione, a które czekają, osobno dla każdego projektu na tym urządzeniu.
- Agent widzi zaległości na starcie zadania, a skrypt je nadrabia.

## 🧩 Z czego się składa
- Lista działań: `defaults/actions.json` (w git, uporządkowana, id = data-slug, nigdy nie używane ponownie).
- Dziennik urządzenia: `state/actions-ledger.json` (poza git, tylko to urządzenie).
- Projekty: wszystkie z rejestru projektów plus `SocratexAI` (ten checkout).
- Projekt, którego folderu nie ma na tym urządzeniu, jest pomijany ("not on this device").

## 🛠️ Komendy
- `sox updates status` - co czeka, co zrobione, co zawiodło (tylko odczyt; `--project`, `--json`, `--brief`).
- `sox updates apply --dry-run` - pokazuje, co by się uruchomiło.
- `sox updates apply --yes` - uruchamia zaległe działania po kolei (`--project`, `--id`).
- `sox updates mark --project P --id ID --result ok|skipped` - ręczny zapis.
- Działanie z `consent: true` rusza tylko z `--yes`; bez tego jest tylko zgłoszone.
- Działanie, które zawiodło, jest zapisane jako `failed` i ponawiane przy następnym `apply`. Nie blokuje innych projektów.

## 🔔 Skąd agent i ty wiecie o zaległościach
- Po `update.py self` i po `git pull` (hook post-merge) pada jedna linia: "N projects have pending actions".
- `sox context --project P` dodaje jedną linię, gdy ten projekt ma zaległe działania.

## ➕ Jak dodać działanie
1. Dopisz wpis na końcu `defaults/actions.json`: `id` (data-slug), `title`, `scope: "project"`, `consent`, `run`, `note`.
2. `run` to lista argv; podstawiane: `{python}`, `{root}` (checkout SocratexAI), `{project}` (folder projektu), `{key}`.
3. Skrypt działania ma być idempotentny (drugi raz nic nie zmienia) i kończyć się kodem różnym od 0 przy błędzie. Ostatnia linia wyjścia trafia do notatki w dzienniku.
4. `consent: true`, gdy działanie zmienia konfigurację agenta lub pliki projektu.
5. Dodaj test i uruchom `build_index.py`.

## 💻 Nowe urządzenie
- Dziennik jest pusty, więc wszystko jest zaległe: to zamierzone.
- Kroki: sklonuj SocratexAI, `sox install`, `sox updates status`, potem `sox updates apply --yes`.
- Projekty, których nie ma na urządzeniu, same się pominą.

## 🧠 Pierwsze działanie: `2026-12-06-memory-redirect`
- Wpisuje `autoMemoryDirectory` do `.claude/settings.local.json` projektu (kopia `.pre-memory.bak`, inne klucze zostają).
- Folder pamięci: storage `repo` -> `<repo>/.socratex-ai/memory`; inaczej `local/projects/<key>/memory`.
- Stare pliki pamięci skrypt tylko liczy ("needs compaction: N files"), nigdy nie kopiuje.
- Agent kompaktuje je ręcznie według `defaults/rules/MEMORY.md`.

## 🔁 Migracje nazw (`defaults/migrations.json`)
- 🗺️ Mapa mówi, co się stało z wycofanym dodatkiem, akcją, id reguły lub plikiem reguł.
- 🔎 `sox updates status` pokazuje pliki konfiguracji ze starymi nazwami.
- ✅ `sox updates apply --yes` (albo `sox migrate`) przepisuje je we wszystkich projektach; kopie trafiają do `state/migration-backups/`.
- 🧱 Usuwasz lub zmieniasz nazwę czegoś dostarczanego: dopisz wpis do mapy (dla dodatków i skilli pilnuje tego test).
