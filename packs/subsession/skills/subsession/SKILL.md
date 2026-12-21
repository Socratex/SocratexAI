---
name: subsession
description: Tworzy nową, pustą subsesję (bez forka) o podanej nazwie, z minimalnym kontekstem wokół tytułu. Użyj gdy user pisze "/subsession <nazwa>" albo "subsession <nazwa>", np. "subsession scheduler GUI".
---

# subsession <nazwa>

User wpisuje `subsession scheduler GUI`: argumentem jest nazwa/temat subsesji.
Efekt: nowa, świeża sesja (NIE fork, bez historii tego czatu), która dostaje tylko tytuł i minimum kontekstu.

## Kroki

1. Weź argumenty skilla jako temat (`<nazwa>`). Brak argumentu: jedno pytanie "Jaka nazwa subsesji?" i stop.
2. Jeśli `mcp__ccd_session__start_session` jest tylko na liście deferred, załaduj je: `ToolSearch` z `select:mcp__ccd_session__start_session`, osobno, w pierwszej wiadomości.
3. Wywołaj `mcp__ccd_session__start_session` (user poprosił wprost, bez karty ofertowej):
   - `initiation`: `user_asked`
   - `context`: `fresh`
   - `title`: `<nazwa>` (max 60 znaków)
   - `name`: slug z nazwy (`[a-z0-9-]`, max 24), np. `scheduler-gui`
   - `use_worktree`: `false` (ten sam katalog projektu, bez nowej gałęzi; ten skill robi pustą sesję pomocniczą, nie osobny branch/PR)
   - `prompt`: tylko tytuł jako temat plus jedno zdanie, że to subsesja wydzielona z czatu o `<kontekst>` i że zakres ustali user. Przykład: `Temat: scheduler GUI. Subsesja wydzielona z czatu o roadmapie Stork/Mule. Zakres ustali user, na razie nic nie rób, poczekaj na polecenie.`
   - `background`: min. 80 znaków, ale też minimalnie: katalog projektu (cwd tego czatu), nazwa czatu-rodzica w kilku słowach, wskazanie gdzie leży plan (jeśli oczywiste z czatu, np. `SocratexAI/local/projects/Stork/PLAN.md`). Bez streszczenia rozmowy, bez list decyzji, bez statusów.
   - `wake_when_done`: `false`
4. Przed wywołaniem: jedna linia pogrubionym tytułem i jedno zdanie, co powstanie.
5. Po starcie odpowiedz jednym zdaniem z linkiem do sesji: `[tytuł](#local_<id>)` (id z wyniku narzędzia). Nic więcej.

## Zasady

- Minimum kontekstu: tytuł + jedno zdanie skąd sesja pochodzi + ewentualnie ścieżka do planu. Nic ponad to, nawet jeśli czat ma dużo ustaleń. User dopowie resztę sam.
- Subsesja ma czekać na polecenie usera, nie zaczynać pracy na własną rękę.
- Nie kontynuuj tematu w tym czacie po utworzeniu subsesji.
- Jedna subsesja na wywołanie.
