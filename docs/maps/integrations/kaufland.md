# Kaufland

Powrót: [Integracje](../integrations.md), [narzędzia](../tools.md).

Kod: [klient](../../../oms/integrations/kaufland/client.py),
[rejestracja MCP](../../../oms/integrations/kaufland/server.py),
[konfiguracja](../../../oms/integrations/kaufland/configure.py).

Jeden kanał `kaufland` wspólnego serwera. Narzędzia tylko do odczytu:
`kaufland_accounts`, `kaufland_storefronts`, `kaufland_units`, `kaufland_order_units`.
Konto jest jawne; oferty i zamówienia wymagają także `storefront`.
Lista rynków pochodzi z API konta, bez przypisywania domyślnego kraju.
Obecność rynku na liście oznacza utworzenie go w panelu, nie aktywność sprzedaży.
Stronicowanie jest ręczne: `limit` 1-100, `offset` >=0, domyślnie 20 rekordów.
Oferty można filtrować przez `id_offer`, pozycje zamówień przez `created_from` w UTC.

Konfiguracja: `python -m oms configure kaufland connect ALIAS` (ukryte pola kluczy),
`status` (lokalne aliasy), `check ALIAS` (odczyt rynków).
Windows Credential Manager przez wspólny Vault, przestrzeń `OMS-v2-Kaufland-MCP`
(z prefiksem `OMS-` przy aktywnej zgodności ze starym katalogiem).
Klucze nie trafiają do plików projektu. Nie zastępuj istniejącego aliasu innym kontem.

API: https://sellerapi.kaufland.com/v2, podpis HMAC-SHA256 pełnego URL z parametrami,
metody, pustego body i timestampu. Brak przekierowań i automatycznych powtórzeń.
Dokumentacja: [REST](https://sellerapi.kaufland.com/?page=rest-api),
[OpenAPI](https://sellerapi.kaufland.com/swagger.json).

Testy: [test_kaufland.py](../../../tests/test_kaufland.py).
Nie dodano operacji zapisu ani synchronizacji cen i stanów.
