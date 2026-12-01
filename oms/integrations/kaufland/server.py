from mcp.types import ToolAnnotations
from .client import Kaufland


def register(server):
    client = Kaufland()
    read = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)
    for name in ('accounts', 'storefronts', 'units', 'order_units'):
        server.tool(name='kaufland_' + name, annotations=read)(getattr(client, name))
