# Weryfikacja OMS v2 - 25.11.2026

Powrót: [AGENTS](../AGENTS.md).

| Kontrola | Wynik |
| --- | --- |
| Testy przez python -m tests.offline | 131 testów, 0 błędów, 0 niepowodzeń, 0 pominięć |
| Blokady rzeczywistych transportów i poświadczeń podczas testów | 0 prób rzeczywistego dostępu; atrapy transportu i kont |
| Rejestracja wszystkich integracji w jednym serwerze | 68 narzędzi MCP, bez duplikatów nazw |
| Kontrola AGENTS i linków dokumentacji | 0 błędów |
| Syntetyczny audyt składu zestawu | Wykryta różnica: 5 butelek w ofercie wobec 4 w produkcie |
| Rzeczywisty handshake klient-serwer MCP przez stdio | initialize i list_tools działają; profil allegro,sellasist: 8 narzędzi |
| Manifest pochodzenia | Każdy plik źródłowy ma zgodną sumę SHA-256; dodano sumy plików docelowych |
| Składnia kodu OMS | Wszystkie moduły Python parsują się poprawnie |

Logi lokalne: data/checks/tests.log, tests-summary.json, tools.json, example-audit.json i mcp-handshake.json.
Są wykluczone z Git. Manifest: [migration-manifest.json](audit/migration-manifest.json).

Wcześniejsze błędy zależności Chatwoot i testu pętli asyncio zostały naprawione przed końcową weryfikacją.
Logi żądań HTTP ze starszego uruchomienia pochodziły z httpx.MockTransport.
Końcowy runner blokuje rzeczywiste HTTPTransport, urllib, zewnętrzne sockety i Windows Credential Manager.
Lokalne sockety pętli asyncio są dozwolone; prawdziwe transporty HTTP pozostają zablokowane.

Nie uruchomiono produkcyjnych operacji, nie przeniesiono sekretów i nie zmieniono klienta MCP.
Nie sprawdzano połączeń z marketplace, transportu HTTP ani pracy lokalnego modelu.
Zakres jeszcze nieprzeniesionych aplikacji opisuje [migracja](migration.md).

## Panel, czat, dane i Chatwoot

- 164 testy offline i 7 testów czatu z atrapą Codex przeszło.
- Panel v2 działa na http://127.0.0.1:18898/. Strona i odczyt danych marż zwróciły HTTP 200. API panelu zgłosiło 10 dostępnych modułów.
- Potwierdzono obecność konfiguracji dziewięciu połączeń w magazynie Windows oraz ustawień Sellasist z dotychczasowego .env. Ważność połączeń u dostawców wymaga odczytu API.
- Potwierdzono istniejącą bazę panelu, konfigurację logowania i historię czatu oraz mapowanie skrzynek Chatwoot.
- Docker potwierdził działanie dotychczasowych kontenerów Rails, Sidekiq, Redis i PostgreSQL.
- Biblioteka treści produktowych: 45 plików o sumach SHA-256 zgodnych ze źródłem.
- Czat publiczny pozostał na poprzednim procesie. Workery v2 są przygotowane do przełączenia po sprawdzeniu kolejki i trybu wysyłki.

## Odczyty kont OMS v2

Potwierdzono 15 odczytów HTTP 200 bez zmian danych marketplace: Allegro (dana24online, onoplus_pl, Direct2You, external_allegro), Sellasist (onoplus, ono_plus), Empik, Media Expert, Erli, eMAG (RO, BG, HU), AliExpress, InPost von Halsky i lokalny Chatwoot.
Temu EU wymaga jeszcze tokenu sklepu.
