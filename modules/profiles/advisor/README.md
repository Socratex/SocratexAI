---
type: doc
title: Profil advisor
description: Opcjonalny moduł doradcy decyzji (Brain i Observer): ogólne narzędzia w setup/, osobiste profile w folderach obok, włączany kluczem profiles
updated: 2026-12-15
---

# Profil advisor
- Moduł półautomatyzuje decyzje właściciela (przewiduje, co by wybrał, na podstawie jego zasad) i zbieranie informacji.
- `setup/`: część ogólna (narzędzia, testy, rola decydenta `AGENT.md`, projekt, szablony nowego profilu). Zero danych osobistych.
- `SocratexDev/`: osobisty profil właściciela (zasady, biasy, wyniki, reguła). Surowe dane NIE leżą w `modules/`: są w `local/advisor/SocratexDev/data/` (gitignorowane). Narzędzia biorą je ze zmiennej `ADVISOR_DATA`, a gdy jej brak, z `<katalog profilu>/data`.
- Włączenie w projekcie: `"profiles": ["advisor"]` w `.socratex/config.json` albo w `local/projects/<klucz>/config.json`.
- Samo włączenie nic nie ładuje: moduł nie ma `RISK-RULES.json`, więc `risk_score.py` go pomija (profil bez tego pliku jest pomijany, nieistniejący profil nadal daje błąd).
- Aktywny profil osobisty nie jest wybierany przez konfigurację (takiego mechanizmu nie ma). Narzędzia biorą katalog profilu (zasady, reguła, wyniki) ze zmiennej `ADVISOR_PROFILE`, a gdy jej brak, z bieżącego katalogu.
- Przykład: `ADVISOR_PROFILE=modules/profiles/advisor/SocratexDev ADVISOR_DATA=local/advisor/SocratexDev/data python3 modules/profiles/advisor/setup/tools/ingest.py status`.
- Brak haka: nic w SocratexAI jeszcze nie wywołuje decydenta automatycznie (zob. `setup/docs/PROPOSAL.md`, otwarte decyzje).
- Nowy profil: skopiuj `setup/templates/*.json` do nowego folderu obok `SocratexDev/` (opis w `setup/README.md`).
- Testy: `python3 -m unittest discover -s modules/profiles/advisor/setup/tests`.
