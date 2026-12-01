from contextlib import nullcontext
from copy import deepcopy
import json
import unittest

import httpx

from oms.integrations.temu.client import ENDPOINT, SKU_LIST, TOKEN_INFO, Temu, sign


class MemoryVault:
    lock = nullcontext()

    def __init__(self):
        self.state = {}

    def load(self):
        return deepcopy(self.state)

    def save(self, payload):
        self.state = deepcopy(payload)


class TemuTest(unittest.TestCase):
    def setUp(self):
        self.vault = MemoryVault()
        self.requests = []
        self.mall = 456
        self.client = Temu(self.vault, httpx.MockTransport(self.respond))
        self.client.save_app('app', 'test-key', 'test-secret')

    def respond(self, request):
        self.assertEqual(str(request.url), ENDPOINT)
        self.assertEqual(request.method, 'POST')
        fields = json.loads(request.content)
        self.assertEqual(fields.pop('sign'), sign(fields, 'test-secret'))
        self.requests.append(fields)
        result = {'mallId': self.mall, 'apiScopeList': [SKU_LIST]} if fields['type'] == TOKEN_INFO else {'skuList': []}
        return httpx.Response(200, json={'success': True, 'result': result})

    def test_token_for_wrong_shop_is_not_saved(self):
        with self.assertRaisesRegex(RuntimeError, 'Shop ID'):
            self.client.save_token('shop', '123', 'test-token', 'app')
        self.assertNotIn('shop', self.vault.state['accounts'])

    def test_shop_authorization_and_bounded_sku_read(self):
        self.client.save_token('shop', '456', 'test-token', 'app')
        self.assertTrue(self.client.check('shop')['sku_scope'])
        self.assertEqual(self.client.skus('shop', 2, page_size=1)['data'], {'skuList': []})
        self.assertEqual([r['type'] for r in self.requests], [TOKEN_INFO, TOKEN_INFO, SKU_LIST])
        self.assertEqual(self.requests[-1]['pageSize'], 1)
        self.assertNotIn('test-token', repr(self.client.accounts()))

    def test_signature_is_order_independent_for_nested_values(self):
        self.assertEqual(sign({'b': 1, 'a': {'z': 2, 'x': 'ż'}}, 's'),
                         sign({'a': {'x': 'ż', 'z': 2}, 'b': 1}, 's'))

