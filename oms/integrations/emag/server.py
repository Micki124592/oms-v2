from typing import Any
from mcp.types import ToolAnnotations
from .gateway import Gateway


def register(server):
    gateway=Gateway();read=ToolAnnotations(readOnlyHint=True,destructiveHint=False,openWorldHint=True)

    @server.tool(annotations=read)
    def emag_markets() -> dict:
        """Rynki eMAG RO/BG/HU, waluty i stan konfiguracji. Brak haseł. Wybieraj rynek jawnie w każdym wywołaniu."""
        return {'markets':gateway.accounts.list()}

    @server.tool(annotations=read)
    def emag_api_operations(search: str='', read_only: bool|None=None) -> dict:
        """Katalog 41 operacji oficjalnego API eMAG 4.5.2. Odczyty POST są oznaczone read_only; POST sam w sobie nie oznacza zmiany danych."""
        return gateway.registry.list(search,read_only)

    @server.tool(annotations=read)
    def emag_api_describe(operation_id: str) -> dict:
        """Parametry, schematy, opisy i odpowiedzi operacji eMAG. Uprawnienia i dostępność poszczególnych funkcji zależą od konta i rynku."""
        return gateway.registry.describe(operation_id)

    @server.tool(annotations=read)
    def emag_api_read(operation_id: str, market: str, body: Any=None, path_params: dict[str,Any]|None=None,
                       query: dict[str,Any]|None=None) -> dict:
        """Odczyt eMAG na jawnie wskazanym rynku ro/bg/hu. Obsługuje POST/read, POST/count oraz udokumentowane GET, w tym PDF/ZPL."""
        return gateway.read(operation_id,market,body,path_params,query)

    @server.tool(annotations=read)
    def emag_api_read_all(operation_id: str, market: str, body: dict[str,Any]|None=None,
                           collection: str='results', max_pages: int=100) -> dict:
        """Pobierz strony odczytu eMAG do JSON, z currentPage/itemsPerPage. complete=false i next_body oznaczają konieczność kontynuacji. Nie mieszaj walut i identyfikatorów różnych rynków."""
        return gateway.read_all(operation_id,market,body,collection,max_pages)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,openWorldHint=False))
    def emag_api_prepare(operation_id: str, market: str, body: Any=None,
                          path_params: dict[str,Any]|None=None, query: dict[str,Any]|None=None) -> dict:
        """Przygotuj plan zapisu eMAG bez wysyłania: oferty, ceny, stany, zamówienia, faktury, AWB, zwroty i kampanie. Rynek jest częścią planu. Sprawdź dane biznesowe i dokumentację przed wykonaniem."""
        return gateway.prepare(operation_id,market,body,path_params,query)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=True,idempotentHint=False,openWorldHint=True))
    def emag_api_execute(plan_id: str) -> dict:
        """Wykonaj dokładnie plan eMAG w zakresie konkretnego polecenia użytkownika. Nie ponawia zapisu. Błąd dokumentacji oferty może wystąpić mimo zapisania oferty; sprawdź wynik zamiast ponawiać."""
        return gateway.execute(plan_id)

    return gateway
