# Katalog i synchronizacja Empik

Powrót: [operacje](../operations.md). Kod: [catalog](../../../oms/operations/catalog/cli.py).
Pomoc: `python -m oms catalog --help`.

| Obszar | Plik |
| --- | --- |
| Komendy, pobieranie danych i planowanie | [cli.py](../../../oms/operations/catalog/cli.py) |
| Dopasowania SKU/EAN | [empik_mapping.py](../../../oms/operations/catalog/empik_mapping.py) |
| Plan cen, stanów i usunięć | [empik_sync.py](../../../oms/operations/catalog/empik_sync.py) |
| Katalog i schematy | [catalog.py](../../../oms/operations/catalog/catalog.py) |
| Mapowanie i walidacja produktów | [catalog_mapping.py](../../../oms/operations/catalog/catalog_mapping.py), [catalog_validation.py](../../../oms/operations/catalog/catalog_validation.py) |
| Plan, plik importu, wysyłka i status | [catalog_workflow.py](../../../oms/operations/catalog/catalog_workflow.py), [catalog_cli.py](../../../oms/operations/catalog/catalog_cli.py) |
| Testy | [test_catalog.py](../../../tests/test_catalog.py), [test_empik.py](../../../tests/test_empik.py) |

To przeniesiony, spójny zestaw procedur starego oms_empik.
Zawiera własnych klientów Empik i Sellasist; ich scalenie z klientami MCP wymaga osobnego refaktoringu.
Ustawienia są już wspólne w [settings.py](../../../oms/settings.py).
Nie utożsamiaj tego CLI z katalogiem operacji narzędzia empik_api_*.

Przed użyciem sprawdź komendę i flagi w pomocy. Budowa CSV ani plan nie wysyłają importu.
Komendy importu/synchronizacji mogą zmieniać dane; status i raport importu wymagają osobnego odczytu.
Wartości SELLASIST_API_BASE_URL i klucz dotyczą jednego panelu - zawsze sprawdź host.
