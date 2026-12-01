# Uruchomienie, konfiguracja i weryfikacja

Powrót: [AGENTS](../AGENTS.md).

## Środowisko

Windows, Python >=3.11. Wspólny magazyn korzysta z Windows Credential Manager.
Zależności są zadeklarowane w [pyproject.toml](../pyproject.toml); nie kopiuj starego .venv.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\start.ps1
```

Jedno wejście: python -m oms. Serwer stdio domyślnie; start.ps1 wybiera lokalne .venv, następnie python.
Tryb HTTP słucha na 127.0.0.1:8799/mcp. Port można zmienić, aby nie kolidować ze starym OMS.
Nie wystawiaj tego lokalnego endpointu do Internetu bez uwierzytelnionej warstwy dostępu.

Konfiguracja klienta MCP: program python z wybranego środowiska, argumenty -m oms serve, cwd katalog OMS v2.
Filtr kanałów: --channels allegro,sellasist. Nie wymaga oddzielnych procesów.
Nazwa projektu ze spacją wymaga poprawnego cytowania ścieżek w powłoce.

## Konta

Przy dostępnej poprzedniej instalacji v2 używa jej magazynów Windows i ustawień .env. Bez poprzedniej instalacji używa własnych magazynów OMS-v2-* i lokalnego .env. Szczegóły konfiguracji współdzielonej opisuje [podmapa usług](maps/services.md).
Nie importuj kont i nie odświeżaj tokenów jako testu technicznego.

| Integracja | Konfiguracja / podgląd |
| --- | --- |
| Allegro | python -m oms configure allegro setup, potem connect ALIAS; accounts pokazuje stan |
| Sellasist ono_plus | python -m oms configure sellasist connect; klucz jest wpisywany w ukrytym polu |
| Sellasist onoplus | Opcjonalna ścieżka zgodności przez SELLASIST_API_BASE_URL i SELLASIST_API_KEY w .env; domyślny panel operacyjny to ono_plus |
| Empik | python -m oms configure empik import-config; zmienne EMPIK_API_BASE_URL, EMPIK_SHOP_ID, EMPIK_API_KEY w .env |
| AliExpress | python -m oms configure aliexpress --help; import-config wymaga lokalnych materiałów konfiguracyjnych |
| eMAG | python -m oms configure emag --help; ro/bg/hu mają własne ustawienia |
| Erli / Media Expert | python -m oms configure erli --help albo mediaexpert --help; import z jawnego pliku |
| von Halsky | python -m oms configure vonhalsky --help; OAuth wymaga osobnego przygotowania poświadczeń |
| Temu EU | python -m oms configure temu status; setup, connect i check opisuje podmapa Temu |
| Kaufland | python -m oms configure kaufland connect ALIAS; check ALIAS odczytuje rynki |
| Chatwoot | python -m oms configure chatwoot connect; URL, konto i token podajesz lokalnie |

Dokładne starsze formaty importów: odpowiedni configure.py i config.py w [podmapach](maps/integrations.md).
Nie ujednolicono jeszcze wszystkich formatów wczytywania kont. Nie ma automatycznej migracji sekretów.

## Weryfikacja offline

```powershell
python -m tests.offline
python -m oms check-docs
python -m oms tools
python -m oms audit-links --input examples/links.json --output data/reports/przyklad.json
```

Testy API używają transportów i poświadczeń testowych. Test rejestracji blokuje sieć i odczyt/zapis magazynu.
Wynik testów offline nie dowodzi dostępu produkcyjnego.
Wyniki konkretnego wykonania zapisujemy w [weryfikacji](verification.md).
