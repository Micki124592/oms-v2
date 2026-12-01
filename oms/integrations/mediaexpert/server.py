from typing import Any



from mcp.types import ToolAnnotations



from .gateway import Gateway





def register(server):

    gateway=Gateway()

    read=ToolAnnotations(readOnlyHint=True,destructiveHint=False,openWorldHint=True)

    write=ToolAnnotations(readOnlyHint=False,destructiveHint=True,idempotentHint=False,openWorldHint=True)



    @server.tool(annotations=read)

    def mediaexpert_accounts() -> dict:

        """Lista skonfigurowanych kont Media Expert; bez kluczy API."""

        return {'accounts':gateway.accounts.list()}



    @server.tool(annotations=read)

    def mediaexpert_api_operations(search: str='', group: str='', method: str='') -> dict:

        """Wyszukaj w pełnym katalogu 130 operacji Mirakl Seller API. Nie gwarantuje uprawnień do każdej operacji."""

        return gateway.registry.list(search,group,method)



    @server.tool(annotations=read)

    def mediaexpert_api_describe(operation_id: str) -> dict:

        """Dokumentacja operacji: parametry, wymagane pola, formaty plików, schematy, limity i adres źródłowy."""

        return gateway.registry.describe(operation_id)



    @server.tool(annotations=read)

    def mediaexpert_api_schema(schema_id: str) -> dict:

        """Odczytaj schemat wejścia lub odpowiedzi wskazany przez mediaexpert_api_describe; obsługuje referencje components/schemas/*."""

        if schema_id not in gateway.registry.schemas:

            raise ValueError('Nieznany schemat.')

        return gateway.registry.schemas[schema_id]



    @server.tool(annotations=read)

    def mediaexpert_api_read(operation_id: str, account: str='mediaexpert', path_params: dict[str,Any]|None=None,

                       query: dict[str,Any]|None=None, headers: dict[str,str]|None=None, accept: str|None=None) -> dict:

        """Wykonaj dowolną udokumentowaną operację GET Media Expert. Zwraca dane, stronicowanie i identyfikator odczytu; pliki zapisuje lokalnie."""

        return gateway.read(operation_id,account,path_params,query,headers,accept)



    @server.tool(annotations=read)

    def mediaexpert_api_read_all(operation_id: str, collection: str, account: str='mediaexpert',

                           path_params: dict[str,Any]|None=None, query: dict[str,Any]|None=None, max_pages: int=200) -> dict:

        """Pobierz wszystkie strony listy do lokalnego JSON. collection to pole listy, np. offers lub orders. Zwraca complete=false i next_query, jeśli osiągnięto limit stron lub błąd API."""

        return gateway.read_all(operation_id,collection,account,path_params,query,max_pages)



    @server.tool(annotations=read)

    def mediaexpert_download_export(receipt_id: str, url_index: int=0) -> dict:

        """Pobierz gotowy plik eksportu OF54, TL05 lub OR15 po odczycie statusu OF53/TL04/OR14. Nie wysyła klucza API do zewnętrznego magazynu."""

        return gateway.download_export(receipt_id,url_index)



    @server.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,openWorldHint=False))

    def mediaexpert_api_prepare(operation_id: str, account: str='mediaexpert', path_params: dict[str,Any]|None=None,

                          query: dict[str,Any]|None=None, headers: dict[str,str]|None=None,

                          body: Any=None, content_type: str|None=None, files: list[dict[str,str]]|None=None,

                          body_text: str|None=None, body_file: str|None=None, accept: str|None=None) -> dict:

        """Przygotuj i sprawdź POST/PUT/DELETE bez wysyłania. Obsługuje JSON, XML, pliki i multipart. files=[{field,path,content_type?}], ścieżki w OMS. Dopasowania katalogowe są propozycjami do zatwierdzenia."""

        return gateway.prepare(operation_id,account,path_params,query,headers,body,content_type,files,body_text,body_file,accept)



    @server.tool(annotations=write)

    def mediaexpert_api_execute(plan_id: str) -> dict:

        """Wykonaj dokładnie przygotowany plan tylko w zakresie konkretnej zgody użytkownika na daną zmianę. Może zmieniać oferty, wysyłać wiadomości, anulować zamówienia lub wykonywać zwroty. Nie ponawia niepewnego zapisu. Sukces importu nie oznacza aktywnej oferty."""

        return gateway.execute(plan_id)



    return gateway
