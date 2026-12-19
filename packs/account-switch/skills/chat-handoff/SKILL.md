---
name: chat-handoff
description: Zapisuje listę niezarchiwizowanych czatów (sesji Claude) z sidebaru do pliku handoffu, żeby przejąć je na innym koncie. Użyj gdy user mówi o przejęciu/handoffie/przepięciu konta i chce zapisać swoje aktywne czaty z grupy (np. WORK).
---

# chat-handoff

"Sesje" = czaty usera z Claude w sidebarze (nie foldery ticketów w WORK).

## Kroki

1. Załaduj narzędzia: `ToolSearch select:mcp__ccd_session_mgmt__list_sessions,mcp__ccd_session_mgmt__get_session`.
2. `list_sessions` z `include_archived: false`, `limit: 100`.
   Bez filtra `group`: "WORK" w sidebarze to projekt (cwd), nie grupa (`group` bywa null).
   Filtruj po `cwd` (domyślnie `/home/socratex/PhpstormProjects/SocratexAI`), chyba że user wskazał inny projekt.
   Bieżąca sesja jest pominięta przez narzędzie, dopisz ją ręcznie przez `get_session self`.
3. Dla każdego czatu zbierz: tytuł, grupa, ostatnia aktywność, branch/PR, `link`.
   Niczego nie zgaduj. Brak pola = puste.
4. Zapisz `/home/socratex/PhpstormProjects/SocratexAI/local/handovers/ACTIVE-CHATS.md`:
   - nagłówek z datą i projektem (cwd)
   - tabela: Tytuł | Ostatnia aktywność | Branch/PR | Ticket (jeśli jest w tytule/branchu) | Link
   - sekcja "Luki": czego nie dało się ustalić
5. Transkrypty tylko na prośbę: `export_transcript` zapisuje zip do Downloads (limit 6/h).
   Nie eksportować hurtem bez pytania.

## Zasady

- Pisać po polsku, krótko, bez `;` i `—`, jedno zdanie na linię.
- Treść czatów nie jest czytana, tylko metadane.
- Stan ticketu żyje w `SocratexAI/local/tickets/<PREFIX>/<TICKET>/STATE.*`, plik czatów tylko wskazuje.
- Nie archiwizować ani nie usuwać czatów bez jawnej prośby.
