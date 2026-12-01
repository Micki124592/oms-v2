from contextlib import nullcontext
import hashlib
import hmac
import unittest
from unittest.mock import patch

import httpx
from oms.integrations.kaufland.client import Kaufland, sign


class FakeVault:
    lock = nullcontext()

    def __init__(self):
        self.state = {}

    def load(self):
        return self.state

    def save(self, state):
        self.state = state


class KauflandTests(unittest.TestCase):
    def client(self, handler):
        vault = FakeVault()
        client = Kaufland(vault, httpx.MockTransport(handler))
        client.save('test', 'a' * 32, 'b' * 64)
        return client

    def test_documented_signature(self):
        self.assertEqual(sign('POST', 'https://sellerapi.kaufland.com/v2/units/', '', 1411055926,
                              'a7d0cb1da1ddbc86c96ee5fedd341b7d8ebfbb2f5c83cfe0909f4e57f05dd403'),
                         'da0b65f51c0716c1d3fa658b7eaf710583630a762a98c9af8e9b392bd9df2e2a')

    def test_signed_market_and_encoded_query(self):
        requests = []
        def handler(request):
            requests.append(request)
            message = '\n'.join(['GET', str(request.url), '', request.headers['Shop-Timestamp']])
            self.assertEqual(request.headers['Shop-Signature'], hmac.new(b'b' * 64, message.encode(), hashlib.sha256).hexdigest())
            self.assertEqual(request.method, 'GET')
            return httpx.Response(200, json={'data': ['pl']} if request.url.path.endswith('/storefront') else {'data': [], 'pagination': {'total': 0}})
        client = self.client(handler)
        client.units('test', 'pl', id_offer='A & B')
        self.assertEqual(requests[-1].url.params['id_offer'], 'A & B')
        with self.assertRaises(ValueError):
            client.units('test', 'de')
        self.assertEqual(len(requests), 3)
        self.assertNotIn('bbbb', str(client.accounts()))

    def test_errors_redacted(self):
        client = self.client(lambda req: httpx.Response(401, text='private-key'))
        with self.assertRaisesRegex(RuntimeError, '^Kaufland HTTP 401.$'):
            client.storefronts('test')
        with self.assertRaises(ValueError):
            client.units('test', 'pl', limit=101)

    def test_registration_explicit_market(self):
        import asyncio
        from oms.server import build_server
        with patch('oms.integrations.kaufland.client.Vault', return_value=FakeVault()):
            tools = asyncio.run(build_server(('kaufland',)).list_tools())
        units = next(t for t in tools if t.name == 'kaufland_units')
        self.assertTrue(units.annotations.readOnlyHint)
        self.assertEqual(units.inputSchema['required'], ['account', 'storefront'])
