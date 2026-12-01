# Podmapa narzędzi

Powrót: [AGENTS](../../AGENTS.md). Narzędzia rejestruje [jeden serwer](../../oms/server.py).

| Grupa | Narzędzia / sposób odkrywania | Kod i szczegóły |
| --- | --- | --- |
| Allegro | allegro_accounts, allegro_connect, allegro_connect_status, allegro_offers, allegro_offer | [Podmapa](integrations/allegro.md) |
| Sellasist | sellasist_accounts, sellasist_read | [Podmapa](integrations/sellasist.md) |
| Empik | empik_api_*: operacje, schemat, odczyt, plan, wykonanie | [Podmapa](integrations/empik.md) |
| AliExpress | aliexpress_*: konta, produkty, operacje i plany | [Podmapa](integrations/aliexpress.md) |
| eMAG | emag_api_*: operacje i plany z jawnym rynkiem | [Podmapa](integrations/emag.md) |
| Erli | erli_api_*: operacje i plany | [Podmapa](integrations/erli.md) |
| Media Expert | mediaexpert_api_* | [Podmapa](integrations/mediaexpert.md) |
| von Halsky | vonhalsky_api_* | [Podmapa](integrations/vonhalsky.md) |
| Chatwoot | chatwoot_connection, inboxes, conversations, conversation, messages, contacts, contact | [Podmapa](integrations/chatwoot.md) |
| Temu EU | temu_accounts, temu_connection, temu_skus | [Podmapa](integrations/temu.md) |
| Kaufland | kaufland_accounts, kaufland_storefronts, kaufland_units, kaufland_order_units | [Podmapa](integrations/kaufland.md) |
| Audyt powiązań | oms_audit_links: znormalizowane dane, lokalny raport | [Procedura i format](operations/links.md) |
| Lokalny wykonawca | `serve --compact`: odkrywanie i wykonanie istniejących narzędzi przez mały katalog | [Asystent](assistant.md), `oms/assistant_mcp.py`, `tests/test_assistant_mcp.py` |
| Zatwierdzone procedury wykonawcy | `oms_apply_procedure`: obliczenia z walidacją i ograniczony odczyt Allegro | [Asystent](assistant.md), `oms/agent/execution.py`, `tests/test_agent_procedures.py` |

Aktualną listę nazw uzyskasz przez `python -m oms tools`; polecenie nie wykonuje odczytów API.
Pełne parametry narzędzi pochodzą z MCP, a szczegółowe katalogi API odkrywaj przez narzędzia *_operations i *_schema.
Nie przepisuj całych katalogów do dokumentacji.

`--channels allegro,sellasist` ogranicza widoczne narzędzia jednego serwera.
Operacja audytu pozostaje dostępna przy każdym wyborze kanałów.
Narzędzia zapisu zachowują planowanie i kontrolę potwierdzeń ze źródłowych integracji.
Adnotacje MCP są opisem; nie zastępują uprawnień i walidacji kodu.
