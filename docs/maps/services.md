# Panel, czat i Chatwoot

Powrót do [AGENTS.md](../../AGENTS.md).

| Usługa | Kod i wejście | Przejęty stan |
| --- | --- | --- |
| OMS Control | [start.ps1](../../admin_panel/start.ps1), port 8798 | baza panelu, dane marż, stan Herdr |
| Zdalny czat Codex | [start.ps1](../../remote_chat/start.ps1), port 8795 | login, historia, konfiguracja adresu i logowanie Codex |
| Chatwoot | [Compose](../../chatwoot/compose.yaml) | dotychczasowy projekt Docker oms-chatwoot z tymi samymi wolumenami |
| Import rozmów | [sync_marketplaces.py](../../chatwoot/sync_marketplaces.py) | mapowanie skrzynek i zapis ostatniej synchronizacji |
| Kolejka odpowiedzi | [outbound_worker.py](../../chatwoot/outbound_worker.py), [start-outbound.ps1](../../chatwoot/start-outbound.ps1) | stan kolejki, pliki potwierdzeń i wspólna blokada workera |

Z tego samego konta Windows v2 wykrywa sąsiedni folder OMS. Dla innego położenia ustaw OMS_LEGACY_ROOT.
V2 korzysta z istniejących wpisów Windows Credential Manager i tego samego pliku blokady przy odświeżaniu tokenów.
Odczytuje także ustawienia .env starego OMS. Zmienne środowiskowe mają pierwszeństwo.
Pliki konfiguracji, hasła i bazy pozostają w obecnej instalacji. Zachowaj katalog źródłowy, dopóki korzystasz z tego trybu.
Na drugim komputerze magazyn Windows i wolumeny Docker są osobnymi zasobami. Samo przeniesienie kodu ich nie przeniesie.

## Przełączenie usług

Przed przełączeniem sprawdź porty i zakończ poprzedni panel, czat lub worker. Czat i synchronizacja przychodząca powinny mieć po jednej aktywnej instancji. Worker odpowiedzi ma wspólną blokadę i dziennik.
Czat v2 uruchamia jeden serwer MCP v2 przez stdio i zachowuje pozostałe wpisy z bieżącej konfiguracji Codex. Wymaga MCP w swoim środowisku Python.
Dotychczasowy tunel może prowadzić do tego samego portu 8795. Sprawdź najpierw działanie lokalne i stan tunelu.

Workery v2 współpracują z już istniejącym projektem Compose i korzystają z jego pliku konfiguracji.
Przy świadomym przełączeniu definicji kontenerów użyj [start-compose.ps1](../../chatwoot/start-compose.ps1). Polecenie statusu jest domyślne. Flaga Up może odtworzyć kontenery z zachowaniem nazw wolumenów.
Przed włączeniem wysyłki sprawdź [procedurę odpowiedzi](../../chatwoot/ODPOWIEDZI.md) oraz stan kolejki. Uruchomienie workera aktywnej kolejki może wysyłać wiadomości.
