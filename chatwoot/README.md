# Chatwoot lokalnie i przez Cloudflare Tunnel

Panel lokalny: http://localhost:3001
Odpowiedzi wychodzące: [ODPOWIEDZI.md](ODPOWIEDZI.md) — Allegro/Empik/Media Expert, komunikaty pozostałych kanałów i ochrona przed duplikatami.
Panel publiczny (przez tunel `ewidencja-tunnel-1`): https://obsluga.nextrio.pl

Kontener `rails` jest podłączony również do sieci `ewidencja_private` pod statycznym adresem `172.30.244.13:3000`, a rekord CNAME `obsluga.nextrio.pl` w Cloudflare wskazuje na tunel `5182bfc4-8bef-467d-90bd-62f5289adb5c` (`C:\Users\agnieszka\Documents\ChatGPT\Ewidencja godzin\docker\cloudflared.yml`).

## Skrzynki marketplace i foldery

Utworzono 11 skrzynek API i po 4 zapisane widoki na koncie administratora bok@onoplus.pl.
Foldery są osobistymi widokami administratora. Dostosowane menu wyświetla każdy kanał jako rozwijaną pozycję obok Rozmowy/Wzmianki/Udział, z krótkimi nazwami folderów wewnątrz.
Wewnętrzne nazwy zapisanych widoków nadal zawierają prefiksy dla jednoznacznej identyfikacji; menu usuwa je tylko podczas wyświetlania.
Plik ui/patch_sidebar.py generuje wersję menu dla dokładnie przypiętego obrazu Chatwoot; weryfikuje sumę oryginalnego modułu. Oryginały i manifest są zachowane w ui/.
Compose montuje zmieniony moduł oraz manifest tylko w usłudze rails. Wycofanie wyglądu: usuń te dwa montowania z compose.yaml i odtwórz rails. Aktualizacja obrazu wymaga ponownego przygotowania i sprawdzenia modułu menu.
Menu marketplace jest na głównym poziomie. Ukryte są: ogólna sekcja Rozmowy oraz widoki Rozmowy/Wzmianki/Udział/Bez odpowiedzi, Captain i Companies. To zmiana nawigacji, bez zmiany uprawnień ani usuwania danych.
Allegro grupuje trzy konta, eMAG grupuje trzy rynki. Wewnątrz kont/rynków są cztery foldery. Pozostałe funkcje (zespoły, inne kanały, etykiety, Calls, kontakty, raporty, kampanie, centrum pomocy) są zebrane pod Pozostałe; puste sekcje nadal są pomijane. Ustawienia i My Inbox pozostają oddzielnie.

- Nowe: nierozwiązane (open/pending/snoozed), nieprzypisane do człowieka ani bota.
- W trakcie: nierozwiązane, przypisane do człowieka lub bota.
- Zakończone: resolved.
- Nieodczytane: co najmniej jedna wiadomość przychodząca po agent_last_seen_at; zgodnie z logiką Chatwoot jest to stan wspólny obsługi, a nie indywidualna skrzynka każdego pracownika.

Auto-przypisywanie, powitania i CSAT są wyłączone w utworzonych skrzynkach.
Mapowanie identyfikatorów jest w ../data/chatwoot_marketplaces.json (bez sekretów).

## Synchronizacja wiadomości z marketplace

Skrypt `chatwoot/sync_marketplaces.py` pobiera rozmowy, zgłoszenia, wiadomości oraz załączniki ze wszystkich 11 kanałów (**Empik**, **Media Expert**, 3 konta **Allegro**, 3 rynki **eMAG** RO/BG/HU, **Erli**, **InPost · von Halsky** oraz **AliExpress · Onoplus.pl**) i ładuje je przez `extensions/marketplace_import.rb`:

- Jednorazowy pełny import / dosynchronizowanie historii:

      .venv-allegro/Scripts/python.exe chatwoot/sync_marketplaces.py

- Szybka synchronizacja przyrostowa (tylko ostatnio zmienione wątki):

      .venv-allegro/Scripts/python.exe chatwoot/sync_marketplaces.py --incremental

- Ciągła synchronizacja na żywo w tle (co 60 sekund):

      .venv-allegro/Scripts/python.exe chatwoot/sync_marketplaces.py --watch --interval 60

Widoki Nieodczytane używają małego rozszerzenia extensions/oms_saved_views.rb zamontowanego tylko do odczytu w Rails i Sidekiq.
Flaga oms_unread_only=true jest przechowywana obok payload w zapytaniu folderu. Standardowy edytor folderów jej nie obsługuje: zmiana warunków przez edytor może usunąć tę flagę, dlatego te widoki utrzymujemy przez integrację.
Przed aktualizacją obrazu Chatwoot należy ponownie wykonać verify_saved_views.rb; test sprawdza statusy, izolację skrzynek oraz znikanie odczytanych wiadomości, a wszystkie dane testowe wycofuje transakcją.

Konfiguracja oparta na oficjalnym docker-compose.production.yaml projektu Chatwoot.
Pierwszy administrator jest tworzony w kreatorze /installation/onboarding.
Rejestracja kolejnych kont jest wyłączona. SMTP i integracje marketplace/MCP nie są jeszcze skonfigurowane.

## Uruchomienie (z katalogu OMS)

    docker compose -f chatwoot/compose.yaml up -d

## Zatrzymanie

    docker compose -f chatwoot/compose.yaml stop

## Stan

    docker compose -f chatwoot/compose.yaml ps

## Logi

    docker compose -f chatwoot/compose.yaml logs --tail 100 rails sidekiq

Dane są w wolumenach oms-chatwoot_postgres_data, oms-chatwoot_storage_data i oms-chatwoot_redis_data.
Plik .env zawiera lokalne sekrety. Nie należy go publikować ani dodawać do repozytorium.
Nie używaj polecenia down --volumes, jeśli chcesz zachować dane.
Start po restarcie komputera wymaga uruchomionego Docker Desktop.
Przed aktualizacją należy wykonać kopię bazy, załączników i .env; uruchomiony obraz aplikacji jest przypięty do digestu.
