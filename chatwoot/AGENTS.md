# Chatwoot — uzupełnienie lokalne
- Wybierz ścieżkę: kontenery, synchronizacja przychodząca, wysyłka albo interfejs.
- Kontenery i UI: [README](README.md); wysyłka: [ODPOWIEDZI](ODPOWIEDZI.md).
- Odczyt MCP znajduje się w sąsiednim `chatwoot_mcp`; sam nie uruchamia workera.
- Dokumentacja nie potwierdza włączonej wysyłki. Aktywację wykonuj wyłącznie w zakresie polecenia.
- Przy `uncertain` nie ponawiaj w ciemno i nie kasuj potwierdzeń.
- `ui/patch_sidebar.py` i manifesty czytaj przed dużymi wygenerowanymi plikami JS.
- Skrypty Ruby verify wymagają bazy/kontenerów; zwykłe testy adapterów są w `tests/test_chatwoot_outbound.py` projektu.
