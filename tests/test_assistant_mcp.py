import asyncio
import json
from pathlib import Path
import tempfile
import unittest

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from oms.assistant_mcp import build_compact_server


class CompactMcpTests(unittest.TestCase):
    def setUp(self):
        self.backend = FastMCP('fake')
        self.calls = []

        @self.backend.tool(annotations=ToolAnnotations(readOnlyHint=True))
        def fake_read(account: str, large: bool = False) -> dict:
            self.calls.append(('read', account))
            return {'account': account, 'text': 'x' * (4000 if large else 10)}

        @self.backend.tool(annotations=ToolAnnotations(readOnlyHint=False))
        def fake_write(account: str) -> dict:
            self.calls.append(('write', account))
            return {'ok': True}

        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.server = build_compact_server(self.backend, Path(self.temporary.name))

    def call(self, tool_name, **arguments):
        value = asyncio.run(self.server.call_tool(tool_name, arguments))
        if isinstance(value, tuple):
            value = value[1] if value[1] is not None else value[0]
        if isinstance(value, list):
            return json.loads(value[0].text)
        return value

    def test_discovery_and_original_argument_validation(self):
        self.assertEqual(self.call('oms_find', query='fake_read')['tools'][0]['name'], 'fake_read')
        schema = self.call('oms_schema', name='fake_read')
        self.assertIn('account', schema['inputSchema']['required'])
        result = self.call('oms_read', name='fake_read', arguments={'account': 'explicit'})
        self.assertEqual(result['account'], 'explicit')
        with self.assertRaises(Exception):
            self.call('oms_read', name='fake_read', arguments={})

    def test_write_cannot_pass_through_read_tool(self):
        with self.assertRaisesRegex(Exception, 'Write operation rejected'):
            self.call('oms_read', name='fake_write', arguments={'account': 'explicit'})
        self.assertEqual(self.calls, [])
        self.call('oms_write', name='fake_write', arguments={'account': 'explicit'})
        self.assertEqual(self.calls, [('write', 'explicit')])

    def test_large_results_are_archived_and_paged_without_path_access(self):
        result = self.call('oms_read', name='fake_read', arguments={'account': 'a', 'large': True})
        self.assertFalse(result['complete'])
        rest = self.call('oms_result', result_id=result['result_id'], offset=result['next_offset'])
        self.assertGreater(rest['next_offset'], result['next_offset'])
        with self.assertRaises(Exception):
            self.call('oms_result', result_id='../../credentials')

    def test_guide_cannot_read_credentials_or_arbitrary_paths(self):
        for path in ('.env', '../OMS/.env', 'oms/credentials.py'):
            with self.assertRaisesRegex(Exception, 'Only AGENTS'):
                self.call('oms_guide', path=path)


if __name__ == '__main__':
    unittest.main()
