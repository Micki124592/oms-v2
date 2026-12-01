# Temu EU

Powrót do [mapy integracji](../integrations.md).

Temu korzysta z istniejącego wspólnego serwera MCP. [Klient](../../../oms/integrations/temu/client.py) podpisuje żądania i wysyła je do routera EU. [Magazyn danych odbiorców](../../../oms/integrations/temu/secure_store.py) zachowuje dotychczasową nazwę klucza szyfrowania. Dane aplikacji i token sklepu są przechowywane oddzielnie za pomocą [wspólnego magazynu Windows](../../../oms/credentials.py).

- `python -m oms configure temu status` pokazuje stan lokalny.
- `python -m oms configure temu setup onoplus` zapisuje klucz i sekret aplikacji z ukrytego wejścia.
- `python -m oms configure temu connect ALIAS --shop-id ID --app-account onoplus` sprawdza i zapisuje token sklepu z ukrytego wejścia.
- `python -m oms configure temu check ALIAS` weryfikuje zapisany token.
- MCP: `temu_accounts`, `temu_connection` oraz `temu_skus`. Odczyt SKU wymaga jawnego filtra statusu zgodnego z dokumentacją aplikacji.

Aplikacja wymaga autoryzacji sklepu w Seller Center. Połączenie i uprawnienie do odczytu SKU trzeba potwierdzić na routerze EU.

Źródła: [podpis](https://partner-eu.temu.com/documentation?menu_code=98501210a0cc465695e6d94e364bb83c&sub_menu_code=51bad7095f434b198df3996d3f2adfa1), [informacje o tokenie](https://partner.temu.com/documentation?menu_code=fb16b05f7a904765aac4af3a24b87d4a&sub_menu_code=93de550b56c8417caccb88824be3e614), [przykład odczytu SKU](https://partner-us.temu.com/documentation?menu_code=38e79b35d2cb463d85619c1c786dd303&sub_menu_code=d221eb4428114e46b91f0e99277891ec).

Dla dwóch sklepów użyj dwóch aliasów. Przed zapisem aplikacja porównuje Shop ID z mallId odczytanym z tokenu.
