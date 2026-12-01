from typing import Any
from mcp.types import ToolAnnotations
from .gateway import Gateway


def register(server):
    gateway=Gateway()
    read=ToolAnnotations(readOnlyHint=True,destructiveHint=False,openWorldHint=True)

    @server.tool(annotations=read)
    def vonhalsky_accounts() -> dict:
        """Konta InPost von Halsky: środowisko, organizacja, zakresy i ważność tokenu. Bez sekretów. Kontekst organizacji jest przypięty do konta."""
        return {'accounts':gateway.accounts.list()}

    @server.tool(annotations=read)
    def vonhalsky_api_operations(search: str='', group: str='', method: str='') -> dict:
        """Katalog 64 operacji produkcyjnego API von Halsky 1.7.9: kategorie, oferty, stany/ceny, promocje, kampanie, zamówienia, zwroty, reklamacje i refundacje."""
        return gateway.registry.list(search,group,method)

    @server.tool(annotations=read)
    def vonhalsky_api_describe(operation_id: str) -> dict:
        """Dokumentacja operacji von Halsky: wymagane zakresy, pola, parametry i formaty. organizationId jest automatycznie ustawiany z konta. API Prod opisuje wersję funkcji; połączenie używa hosta produkcyjnego z oficjalnych wytycznych."""
        return gateway.registry.describe(operation_id)

    @server.tool(annotations=read)
    def vonhalsky_api_schema(schema_id: str) -> dict:
        """Odczytaj schemat wejścia/odpowiedzi podany przez describe, również components/schemas/*."""
        if schema_id not in gateway.registry.schemas:raise ValueError('Nieznany schemat.')
        return gateway.registry.schemas[schema_id]

    @server.tool(annotations=read)
    def vonhalsky_api_read(operation_id: str, account: str='vonhalsky',
                            path_params: dict[str,Any]|None=None, query: dict[str,Any]|None=None,
                            headers: dict[str,str]|None=None, accept: str|None=None) -> dict:
        """Odczyt GET marketplace InPost von Halsky, również załączników i statusów poleceń. Token jest odnawiany automatycznie. Lista organizacji wymaga odpowiedniego typu integracji; dla bezpośredniego sklepu używamy organizationId z panelu."""
        return gateway.read(operation_id,account,path_params,query,headers,accept)

    @server.tool(annotations=read)
    def vonhalsky_api_read_all(operation_id: str, account: str='vonhalsky',
                                query: dict[str,Any]|None=None, path_params: dict[str,Any]|None=None,
                                max_pages: int=100) -> dict:
        """Eksport GET limit/offset do JSON, maksymalnie 30 pozycji na stronę. complete=false wymaga kontynuacji z next_query. Dane w pliku mogą zawierać dane klientów."""
        return gateway.read_all(operation_id,account,query,path_params,max_pages)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,openWorldHint=False))
    def vonhalsky_api_prepare(operation_id: str, account: str='vonhalsky',
                               path_params: dict[str,Any]|None=None, query: dict[str,Any]|None=None,
                               headers: dict[str,str]|None=None, body: Any=None,
                               content_type: str|None=None, files: list[dict[str,str]]|None=None,
                               body_text: str|None=None, body_file: str|None=None, accept: str|None=None) -> dict:
        """Przygotuj lokalny plan POST/PATCH/PUT/DELETE bez wysyłania. Oferty, promocje, kampanie, zamówienia, zwroty i reklamacje. JSON, merge-patch i multipart zgodnie ze schematem. Pliki muszą znajdować się w OMS."""
        return gateway.prepare(operation_id,account,path_params,query,headers,body,content_type,files,body_text,body_file,accept)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=True,idempotentHint=False,openWorldHint=True))
    def vonhalsky_api_execute(plan_id: str) -> dict:
        """Wyślij dokładnie przygotowany plan von Halsky tylko w zakresie polecenia użytkownika. Refundacje zwracają pieniądze, promocje i kampanie mogą kosztować, publikacje zmieniają widoczność ofert. Nie ponawia niepewnego zapisu. HTTP 202 oznacza przyjęcie polecenia, sprawdź status commandId."""
        return gateway.execute(plan_id)

    return gateway
