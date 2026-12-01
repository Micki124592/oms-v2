# Podmapa operacji biznesowych

Powrót: [AGENTS](../../AGENTS.md). Połączenia API opisuje osobno [mapa integracji](integrations.md).

| Procedura | Stan i wynik | Czytaj dalej |
| --- | --- | --- |
| Kontrola istniejących powiązań | Działa offline na znormalizowanych danych; raport rozbieżności, bez zmiany powiązań | [Audyt powiązań](operations/links.md) |
| Empik: mapowania i plan synchronizacji | Przeniesiona procedura CLI: dopasowania, plany cen/stanów, plany usunięć | [Katalog i synchronizacja Empik](operations/catalog.md) |
| Empik: katalog produktów | Przeniesione przygotowanie danych, walidacja, import i sprawdzanie statusu | [Katalog i synchronizacja Empik](operations/catalog.md) |

Audyt powiązań nie pobiera jeszcze automatycznie ofert i produktów z API.
Adaptery danych platform do wspólnego formatu są kolejnym krokiem, wymagającym weryfikacji pól każdej platformy.
Nie ma jeszcze ogólnej procedury automatycznej naprawy powiązań, rentowności ani porównania wszystkich stanów.
Nie twórz dla planowanych funkcji pustych modułów.

Każda nowa procedura powinna określać źródła i zakres danych, reguły dopasowania, wynik,
skutki zapisu oraz sposób potwierdzenia. Obliczenia i reguły wykonuje kod, model objaśnia wynik.
