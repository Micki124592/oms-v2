"""Registration of the existing Allegro API tools."""
from mcp.types import ToolAnnotations
from oms.credentials import Vault
from .core import Allegro


def register(server):
    client = Allegro(Vault())
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, openWorldHint=True)
    tools = (
        ('allegro_accounts', client.accounts, 'Lista podłączonych kont bez tokenów.', read),
        ('allegro_connect', client.begin, 'Rozpocznij podłączenie jawnie wskazanego konta Allegro; pokaż link i kod.', write),
        ('allegro_connect_status', client.finish, 'Sprawdź zgodę Allegro i zapisz połączenie; przestrzegaj retry_after.', write),
        ('allegro_offers', client.offers, 'Pobierz oferty wybranego konta, ze stronicowaniem i wyszukiwaniem.', read),
        ('allegro_offer', client.offer, 'Pobierz szczegóły oferty na wybranym koncie.', read),
    )
    for name, method, description, annotation in tools:
        server.tool(name=name, description=description, annotations=annotation)(method)
    return client
