# Podmapa asystenta i modelu

Powrót: [AGENTS](../../AGENTS.md).

OMS v2 jest serwerem narzędzi i zestawem procedur. Klient OpenCode korzysta z modeli na serwerze Home przez Tailscale.
Klient musi obsługiwać MCP, wywołania narzędzi, ich wyniki i kontynuowanie zadania.

Przepływ: czat użytkownika -> klient agenta -> model oraz wspólny serwer OMS -> API marketplace.
Zamiana modelu nie wymaga ponownego podziału serwera na kanały.

- Stdio: klient uruchamia python -m oms serve z katalogu tego projektu.
- HTTP: python -m oms serve --transport streamable-http; lokalny adres /mcp na porcie 8799.
- Lista kanałów ogranicza liczbę schematów pokazywanych małemu modelowi, nadal w jednym procesie.
- Hasła i klucze należą do integracji, nie do promptów ani konfiguracji modelu.
- Reguły porównania wykonują procedury z [mapy operacji](operations.md).

Przeniesiono panel remote_chat oparty na Codex app-server. Uruchomienie i użycie zapisanej konfiguracji opisuje [podmapa usług](services.md).
Klient modeli: [uruchomienie, sekrety i testy](../../tools/local_models/README.md).
Konfiguracja OpenCode 2.4.1: `opencode.json`; domyślny model `oms/oms-qwen`.
OpenCode uruchamia jeden serwer `python -m oms serve --compact` ze wszystkimi kanałami.
Profil `oms-worker` odkrywa narzędzia i schematy na żądanie; nie ładuje 71 pełnych definicji.
Implementacja: `oms/assistant_mcp.py`; testy offline: `tests/test_assistant_mcp.py`.
Odczyty są dozwolone, `oms_write` wymaga potwierdzenia klienta; kod odrzuca zapis przez `oms_read`.
Duże wyniki trafiają do `data/agent-results/`, fragmenty udostępnia `oms_result`.
Mapy i procedury są dostępne przez ograniczony `oms_guide`.
Kontekst Qwena to 4096 tokenów; długie zadania nadal wymagają dzielenia na etapy.
Start z kluczem procesu: `start-opencode.ps1`. Nie uruchamia automatycznie workerów ani wysyłki.
Test rzeczywisty potwierdził odczyt kont i jednej oferty Allegro oraz końcową odpowiedź modelu;
szczegóły i ograniczenia w instrukcji klienta. Pozostałych API nie testowano produkcyjnie.
Pamięć procedur i dispatcher zadań: `oms/agent/catalog.json`, `memory.py`, `runner.py`.
Kontrakty i kontrole: `oms/agent/contracts.py`; wykonanie przez istniejący MCP: `execution.py`.
Testy offline: `tests/test_agent_procedures.py`. Katalog zatwierdza Codex; model nie może aktywować własnej poprawki.
Zadania uruchamiaj przez `tools/local_models/client.py task`; instrukcje są obowiązkowo dołączane przed wykonaniem.
Tryb OpenCode otrzymuje manifest ograniczający procedurę, konto, payload, czas i liczbę wywołań.
Odpowiedź modelu i wynik potwierdzony przez kod są zapisywane osobno. Ekstrakcja semantyczna wymaga oceny Codexa.
Zwykły swobodny czat OpenCode nie ma gwarancji wybranego szablonu; do delegowania używaj trybu task.
Stała kolejka, samodzielna promocja umiejętności i trening wag nie są wdrożone.

Ocena prostych zadań: `tools/local_models/evaluate.py`; wykonanie modelu i niezależnej
referencji Codexa odbywa się równolegle, bez przekazywania referencji modelowi.
Zakres, polecenia i ograniczenia: sekcja testów porównawczych w instrukcji klienta.
Rozszerzone próby uczenia i transferu: `tools/local_models/evaluate_learning.py`.
Testy kontrolowanego wykonania: `tools/local_models/evaluate_tasks.py`;
zbiorczy raport: `data/agent-learning/learning-report.html`, odtwarzanie przez `report_learning.py` w tym samym katalogu narzędzi.
