# Przegląd starego OMS - 25.11.2026

Przegląd przed przygotowaniem v2. Nie usunięto ani nie przeniesiono plików źródłowych.
Git starego OMS pokazuje pliki projektu jako nieśledzone; nie daje tu historii do potwierdzania pochodzenia.

## Wyniki

| Pozycja | Dowód i ocena | Decyzja dla v2 |
| --- | --- | --- |
| `Przeanalizuj`, `głównych`, `modułów`, `strukturę` | Cztery pliki 0 B; ich nazwy układają się we fragment polecenia. Prawdopodobne przypadkowe artefakty, brak treści biznesowej. | Nie kopiować. Kandydaci do usunięcia po przeglądzie. |
| `PROJECT_MAP.txt` | 4,394,406 B; początek to lista bezwzględnych ścieżek, także konfiguracji i środowisk. Wygenerowany spis, nie instrukcja nawigacyjna. | Nie kopiować; zastępuje go AGENTS i podmapy. |
| `.aider.tags.cache.v4/`, `.aider*` | Pamięć podręczna i ewentualna historia narzędzia programistycznego. Nie jest kodem OMS. | Nie kopiować; ignorować cache. Historii nie usuwać automatycznie. |
| `AGENT_KNOWLEDGE_OMS.md`, `TODO_AGENT.md` | Ogólne opisy i lista zadań; m.in. role/użytkownicy panelu, których ten przegląd nie potwierdza. To materiał roboczy, a nie źródło aktualnych możliwości. | Nie kopiować jako instrukcji. |
| Narzędzia kopii i odtwarzania komputera | Obsługują profil Windows, Codex, przeglądarki i Docker; zakres szerszy od OMS. Lista niżej. | Zostawić w starym projekcie; nie włączać do serwera OMS. |
| `allegro_mcp/copy_offer.py`, `tools/rebind_*`, `mark_*`, `fix_two_sets.py` | Procedury historycznych, konkretnych zmian; copy_offer ma wpisane konkretne konto/ofertę i folder eksportu. | Nie przenosić jako ogólnych narzędzi; zachować do rozliczenia historii. |
| `data/`, `outputs/`, `_migration_backup/` | Raporty, stany i kopie. Brak podstaw do uznania całych katalogów za śmieci. | Nie kopiować hurtowo. Zachować oryginały. |
| `docs/airtable/`, `docs/fakturownia/` | Historyczne materiały innej integracji; poprzednia dokumentacja oznacza je jako materiały dostawców. | Poza pierwszym zakresem migracji; bez oceny ich kompletności. |
| `.env`, magazyny poświadczeń, konfiguracja klienta | Konfiguracja wrażliwa; nie odczytywano wartości. | Nie kopiować. V2 ma własną przestrzeń poświadczeń. |

## Narzędzia dotyczące odtwarzania komputera

- `tools/Dokoncz-kopie-Codex.cmd`
- `tools/Dokoncz-kopie-przegladarek.cmd`
- `tools/INSTALACJA-I-ODTWORZENIE.md`
- `tools/Przywroc-Codex.cmd`
- `tools/Przywroc-klucze.cmd`
- `tools/Przywroc-pliki.cmd`
- `tools/Przywroc-pliki.ps1`
- `tools/reinstall_backup.py`
- `tools/reinstall_browser_sync.py`
- `tools/reinstall_credentials.py`
- `tools/reinstall_docker.py`
- `tools/reinstall_final_sync.py`
- `tools/reinstall_rebase_codex.py`
- `tools/reinstall_restore_volumes.py`
- `tools/reinstall_verify.py`

## Granice przeglądu

Sprawdzono metadane i wybrane źródła wskazane powyżej, a nie semantykę każdego pliku.
Nie skanowano zawartości `.git`, środowisk, danych klientów, kopii, sesji i wygenerowanych zasobów Chatwoot.
Związane z OMS aplikacje `admin_panel`, `remote_chat`, `chatwoot` i biblioteka zdjęć nie są śmieciami.
Ich przeniesienie wymaga osobnego sprawdzenia zależności; nie zostały uruchomione ani skopiowane w tej migracji rdzenia.
Nie potwierdzono innych konkretnych plików całkowicie obcych projektowi.

Szczegółowy spis metadanych: [inventory.json](inventory.json).
