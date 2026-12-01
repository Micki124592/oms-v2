# Zakres przeniesienia do OMS v2

Powrót: [AGENTS](../AGENTS.md). Data: 25.11.2026.

## Przygotowane

- Jeden serwer MCP i jedno wejście python -m oms; brak osobnych wejść serwerowych kanałów.
- Dziesięć integracji w oms/integrations, z niezbędnymi rejestrami JSON.
- Wspólna obsługa poświadczeń i ustawień z obsługą istniejącej instalacji.
- Procedury Empik CLI/katalog w oms/operations/catalog.
- Audyt znormalizowanych powiązań, obejmujący model, wariant, ilość i skład zestawu.
- Przeniesione testy integracji i procedur; nowe testy audytu i rejestracji serwera.
- AGENTS jako mapa wejściowa i krótkie podmapy narzędzi, integracji i operacji.

Manifest pochodzenia: [migration-manifest.json](audit/migration-manifest.json).
Późniejsze zmiany porządkujące importy, lokalizacje i poświadczenia oznaczają, że pliki docelowe nie są kopiami bajt w bajt.

## Uzupełnienie migracji

- Panel, zdalny czat, definicja Chatwoot, import i worker odpowiedzi: [usługi](maps/services.md).
- Biblioteka zdjęć i [procedury treści](SELLASIST_UNIVERSAL_DESCRIPTION.md).
- Klient odczytu Temu EU i magazyn danych w istniejącym pakiecie integracji: [Temu](maps/integrations/temu.md).

## Pozostawione w starym projekcie

- Narzędzia przeglądarkowe agenta cen.
- Historyczne eksportery Allegro i jednorazowe kopiowanie konkretnej oferty.
- Dane historyczne, kopie komputera i skrypty jednorazowych korekt.

Te elementy nie są automatycznie śmieciami. Każdy wymaga osobnego sprawdzenia przed przeniesieniem.
V2 nie jest jeszcze pełnym zastępstwem wszystkich aplikacji pobocznych starego OMS.

## Ograniczenia

V2 odwołuje się do zapisanych kont, danych i konfiguracji poprzedniej instalacji. Przełączenie publicznego czatu i uruchomienie workerów to osobne czynności operacyjne opisane w podmapie usług. Model lokalny pozostaje poza tym etapem.
Audyt powiązań wymaga znormalizowanego wejścia; automatyczne pobranie i normalizacja danych z API nie są jeszcze gotowe.
Procedury katalogowe zachowują własnych starszych klientów API - konsolidacja to osobny etap.
Przegląd porządków nie usuwa żadnych plików starego projektu.
