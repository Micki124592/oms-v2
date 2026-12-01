from typing import Any
from mcp.types import ToolAnnotations
from .core import Gateway,METHODS


def register(server):
    gateway=Gateway()
    read=ToolAnnotations(readOnlyHint=True,destructiveHint=False,openWorldHint=True)

    @server.tool(annotations=read)
    def aliexpress_accounts() -> dict:
        """Podłączone konta AliExpress i znany termin ważności tokenów; bez sekretów."""
        return {'accounts':gateway.accounts.list()}

    @server.tool(annotations=read)
    def aliexpress_api_methods(search: str='') -> dict:
        """Lista opisanych metod. Inne metody aliexpress.* i /aliexpress/... są dostępne przez przygotowanie operacji, po sprawdzeniu dokumentacji i uprawnień aplikacji."""
        return {'methods':[{'method':k,**v} for k,v in METHODS.items() if search.casefold() in (k+' '+v['title']).casefold()],
                'note':'Nie jest to pełny katalog AliExpress. Nie zakładaj uprawnień do metod, których nie zweryfikowano.'}

    @server.tool(annotations=read)
    def aliexpress_api_read(method: str, params: dict[str,Any]|None=None, account: str='aliexpress') -> dict:
        """Odczyt przez zweryfikowaną metodę AliExpress. Obsługuje podpisy, odpowiedzi i odświeżanie wygasłego tokenu."""
        return gateway.read(method,params,account)

    @server.tool(annotations=read)
    def aliexpress_products(page: int=1, page_size: int=50, product_status_type: str='onSelling',
                            sku_code: str|None=None, account: str='aliexpress') -> dict:
        """Pobierz stronę produktów sprzedawcy, ze statusem np. onSelling lub offLine. Parametry listy są serializowane do formatu API."""
        return gateway.products(page,page_size,product_status_type,sku_code,account)

    @server.tool(annotations=read)
    def aliexpress_orders(page: int=1, page_size: int=20, filters: dict[str,Any]|None=None, account: str='aliexpress') -> dict:
        """Lista zamówień AliExpress, domyślnie ostatnie 7 dni. Daty API według czasu US Pacific. Nie zakładaj kompletnej historii bez sprawdzenia stronicowania i statusów (FINISH wymaga osobnego zapytania)."""
        return gateway.orders(page,page_size,filters,account)

    @server.tool(annotations=read)
    def aliexpress_product(product_id: str, account: str='aliexpress') -> dict:
        """Szczegóły produktu, warianty SKU, opis, ceny i stany udostępniane przez AliExpress."""
        return gateway.product(product_id,account)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,openWorldHint=False))
    def aliexpress_api_prepare(method: str, params: dict[str,Any], account: str='aliexpress') -> dict:
        """Przygotuj operację bez wysyłania: ceny, stany, edycja/publikacja i inne API dostępne aplikacji. Sprawdź dokumentację metody oraz parametry; to nie gwarantuje ich poprawności biznesowej."""
        return gateway.prepare(method,params,account)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=True,idempotentHint=False,openWorldHint=True))
    def aliexpress_api_execute(plan_id: str) -> dict:
        """Wyślij przygotowany plan tylko na konkretne polecenie użytkownika dotyczące danej zmiany. Nie wysyłaj wiadomości, nie publikuj i nie zmieniaj cen bez takiego polecenia. Wynik HTTP nie dowodzi sukcesu pozycji. Nie ponawia niepewnego zapisu."""
        return gateway.execute(plan_id)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,openWorldHint=True))
    def aliexpress_connect(account: str='aliexpress') -> dict:
        """Rozpocznij ponowną autoryzację istniejącej aplikacji AliExpress, jeśli tokenów nie da się odświeżyć. Zachowuje poprzednie połączenie."""
        return gateway.connect(account)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,openWorldHint=True))
    def aliexpress_complete_connection(callback_url: str, account: str='aliexpress') -> dict:
        """Zakończ autoryzację pełnym adresem callback podanym przez użytkownika. Sprawdza state oraz tożsamość sklepu przed zastąpieniem tokenów."""
        return gateway.complete_connection(callback_url,account)

    @server.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,openWorldHint=True))
    def aliexpress_refresh_connection(account: str='aliexpress') -> dict:
        """Odśwież token istniejącego konta AliExpress. Nie zmienia ofert ani zamówień. Może wymagać ponownej autoryzacji, jeśli refresh token wygasł."""
        return gateway.refresh(account)

    return gateway
