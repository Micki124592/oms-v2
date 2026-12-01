# Podmapa integracji

Powrót: [AGENTS](../../AGENTS.md). Serwer wspólny: [server.py](../../oms/server.py).
Każda integracja to moduł w tym samym procesie, nie osobna usługa.

| Kanał | Zakres | Podmapa |
| --- | --- | --- |
| Allegro | konta, OAuth, lista i szczegóły ofert | [Allegro](integrations/allegro.md) |
| Sellasist | odczyt produktów, zestawów i powiązań | [Sellasist](integrations/sellasist.md) |
| Empik | katalog operacji Mirakl i importy | [Empik](integrations/empik.md) |
| AliExpress | produkty, warianty, operacje i plany | [AliExpress](integrations/aliexpress.md) |
| eMAG | rynki ro/bg/hu, operacje i plany | [eMAG](integrations/emag.md) |
| Erli | katalog operacji i wykonanie planów | [Erli](integrations/erli.md) |
| Media Expert | Mirakl z własnym kontem i hostem | [Media Expert](integrations/mediaexpert.md) |
| InPost von Halsky | operacje i walidacja danych | [von Halsky](integrations/vonhalsky.md) |
| Temu | autoryzacja sklepu EU i odczyt SKU | [Temu](integrations/temu.md) |
| Kaufland | rynki konta, oferty i pozycje zamówień | [Kaufland](integrations/kaufland.md) |
| Chatwoot | odczyt lokalnej skrzynki | [Chatwoot](integrations/chatwoot.md) |

Wspólne poświadczenia: [credentials.py](../../oms/credentials.py), ustawienia:
[settings.py](../../oms/settings.py), lokalizacje: [config.py](../../oms/config.py).

Moduły AliExpress, Erli i von Halsky korzystają z części mechanizmu planów/walidacji Empik.
Media Expert dziedziczy klienta Mirakl, ale waliduje własny host i konto.
Zależność współdzielonego kodu nie pozwala zamieniać identyfikatorów ani poświadczeń.
