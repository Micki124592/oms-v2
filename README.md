# OMS v2

Uporządkowany rdzeń OMS: jeden serwer MCP, dziewięć modułów integracji i wspólne wejście CLI.
Nawigacja po projekcie zaczyna się w [AGENTS.md](AGENTS.md).

## Uruchomienie na Windows

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\start.ps1
```

Domyślny transport to stdio. Dla klienta HTTP:

```powershell
.\start.ps1 -Transport streamable-http -Port 8799
```

Serwer HTTP słucha na 127.0.0.1. Nie uruchamiaj go równolegle ze starym OMS na tym samym porcie.
Start nie instaluje bibliotek ani nie pobiera modelu. Na drugim komputerze potrzebne są własna instalacja i konfiguracja kont.

```powershell
python -m oms --help
python -m oms tools --channels allegro,sellasist
python -m oms audit-links --input examples/links.json --output data/reports/przyklad.json
python -m oms check-docs
python -m tests.offline
```

Stan i ograniczenia przeniesienia opisuje [migracja](docs/migration.md).
Konfiguracja kont, poświadczeń oraz klienta MCP: [środowisko](docs/development.md).
