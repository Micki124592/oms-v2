from mcp.types import ToolAnnotations
from .client import Temu


def register(server):
    client = Temu()
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)
    for name, method in [('temu_accounts', client.accounts), ('temu_connection', client.check), ('temu_skus', client.skus)]:
        server.tool(name=name, annotations=read)(method)
