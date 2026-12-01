from typing import Any
from mcp.types import ToolAnnotations
from .gateway import Gateway


def register(server):
    gateway = Gateway()
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)

    @server.tool(annotations=read)
    def erli_accounts() -> dict:
        """Konta Erli i ostatnio potwierdzone rynki/uprawnienia. Nie zwraca kluczy API."""
        return {'accounts': gateway.accounts.list()}

    @server.tool(annotations=read)
    def erli_api_operations(search: str = '', read_only: bool | None = None) -> dict:
        """Katalog 84 operacji oficjalnego API Erli: oferty, zamówienia, prowizje, rozliczenia, dostawy, płatności, koszty kampanii, słowniki i hooki. Odczyty mogą używać POST."""
        return gateway.registry.list(search, read_only)

    @server.tool(annotations=read)
    def erli_api_describe(operation_id: str) -> dict:
        """Schematy wejścia i odpowiedzi API Erli. Ceny/kwoty mogą być w groszach. Sprawdź walutę i rynek; nie mieszaj PLN i EUR. Stare inbox jest wycofywane na rzecz changes/_search."""
        return gateway.registry.describe(operation_id)

    @server.tool(annotations=read)
    def erli_api_read(operation_id: str, account: str, body: Any = None,
                      path_params: dict[str, Any] | None = None,
                      query: dict[str, Any] | None = None,
                      headers: dict[str, str] | None = None) -> dict:
        """Odczytaj Erli. headers dopuszcza wyłącznie nagłówki operacji z dokumentacji, np. X-ERLI-MARKET pl/de. Nie oznacza zdarzeń jako przeczytanych. get_me potwierdza sklep, rynki i zakresy klucza."""
        return gateway.read(operation_id, account, body, path_params, query, headers)

    @server.tool(annotations=read)
    def erli_api_read_all(operation_id: str, account: str, body: dict[str, Any] | None = None,
                          max_pages: int = 100, headers: dict[str, str] | None = None) -> dict:
        """Eksport stronicowany produktów, zamówień i rozliczeń. Używa pagination.after; zamówienia używają cursor, aby nie zgubić remisów dat. complete=false wymaga kontynuacji z next_body. Bez potwierdzania odbioru zdarzeń."""
        return gateway.read_all(operation_id, account, body, max_pages, headers)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=False))
    def erli_api_prepare(operation_id: str, account: str, body: Any = None,
                         path_params: dict[str, Any] | None = None,
                         query: dict[str, Any] | None = None,
                         headers: dict[str, str] | None = None) -> dict:
        """Przygotuj lokalny plan zmiany Erli bez wysyłania. Oferty, promocje, ceny, stany, zamówienia, nadania, cenniki, GPSR, warunki, hooki i potwierdzanie zdarzeń. Samo dodanie integracji nie upoważnia do tych zmian."""
        return gateway.prepare(operation_id, account, body, path_params, query, headers)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=True))
    def erli_api_execute(plan_id: str) -> dict:
        """Wyślij dokładnie przygotowany plan Erli w zakresie konkretnego polecenia użytkownika. Bez automatycznych powtórek zapisu. Hooki ujawniają dane wskazanemu odbiorcy; nadania i promocje mogą kosztować. Sprawdź wynik biznesowy, zamrożone pola i aktywne promocje."""
        return gateway.execute(plan_id)

    return gateway
