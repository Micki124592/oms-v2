import asyncio
import socket
import unittest
from unittest.mock import patch

from oms.server import build_server
from oms.docs_check import check
from oms.credentials import SERVICE


class ServerTests(unittest.TestCase):
    def test_all_integrations_register_offline_without_credentials(self):
        # Windows asyncio creates a local socketpair; construct it before blocking network.
        loop = asyncio.new_event_loop()
        self.addCleanup(loop.close)
        with patch.object(socket.socket, 'connect', side_effect=AssertionError('network')), \
             patch('keyring.backends.Windows.WinVaultKeyring.get_password', side_effect=AssertionError('credential read')), \
             patch('keyring.backends.Windows.WinVaultKeyring.set_password', side_effect=AssertionError('credential write')):
            server = build_server()
            tools = loop.run_until_complete(server.list_tools())
        names = [tool.name for tool in tools]
        self.assertEqual(len(names), len(set(names)))
        for name in ('allegro_offers', 'sellasist_read', 'emag_api_read', 'empik_api_read', 'erli_api_read', 'chatwoot_messages', 'oms_audit_links'):
            self.assertIn(name, names)
        self.assertEqual(SERVICE, 'OMS-v2-Allegro-MCP')

    def test_channel_selection_limits_model_tool_catalogue(self):
        names = [tool.name for tool in asyncio.run(build_server(('sellasist',)).list_tools())]
        self.assertEqual(set(names), {'sellasist_accounts', 'sellasist_read', 'oms_audit_links', 'oms_apply_procedure'})

    def test_navigation_links(self):
        self.assertEqual(check(), [])

    def test_allegro_pagination_schema_uses_numbers(self):
        tools = asyncio.run(build_server(('allegro',)).list_tools())
        schema = next(tool.inputSchema for tool in tools if tool.name == 'allegro_offers')
        self.assertEqual(schema['properties']['limit']['type'], 'integer')
        self.assertEqual(schema['properties']['offset']['type'], 'integer')


if __name__ == '__main__':
    unittest.main()
