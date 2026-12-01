from oms.config import WORKSPACE
import gzip
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from oms.integrations.mediaexpert.config import Accounts, WORKSPACE, validate_base_url
from oms.integrations.mediaexpert.gateway import Gateway, Registry


class FakeAccounts:
    def get(self, alias='mediaexpert'):
        if alias != 'mediaexpert':
            raise ValueError('unknown account')
        return {'base_url':'https://tergpl-prod.mirakl.net/api',
                'shop_id':4213,'api_key':'PRIVATE_MEDIAEXPERT_KEY'}


class MediaExpertTests(unittest.TestCase):
    def setUp(self):
        folder = WORKSPACE/'data'/'test-temp'
        folder.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=folder)
        self.addCleanup(self.temp.cleanup)
        self.sent = []
        def respond(request):
            self.sent.append(request)
            return httpx.Response(200, json={'offers':[], 'total_count':0})
        self.g = Gateway(FakeAccounts(), root=Path(self.temp.name), transport=httpx.MockTransport(respond))

    def test_shared_catalogue_with_independent_host_and_store(self):
        self.assertEqual(len(self.g.registry.operations), 130)
        r = self.g.read('OF21', query={'max':1})
        self.assertTrue(r['success'])
        req = self.sent[0]
        self.assertEqual(req.url.host, 'tergpl-prod.mirakl.net')
        self.assertEqual(req.url.params['shop_id'], '4213')
        self.assertEqual(req.headers['authorization'], 'PRIVATE_MEDIAEXPERT_KEY')
        self.assertNotIn('PRIVATE_MEDIAEXPERT_KEY', json.dumps(r))

    def test_other_marketplaces_and_shops_blocked(self):
        for url in ['https://marketplace.empik.com/api', 'https://example.com/api',
                    'https://tergpl-prod.mirakl.net/api?token=x', 'http://tergpl-prod.mirakl.net/api']:
            with self.assertRaises(ValueError):
                validate_base_url(url)
        with self.assertRaises(ValueError):
            self.g.read('OF21', query={'shop_id':5620})
        self.assertEqual(self.sent, [])

    def test_prepare_does_not_send_and_write_executes_once(self):
        # OR28 changes an order; use the documented price-free accept endpoint instead.
        op = self.g.registry.operation('OR21')
        plan = self.g.prepare('OR21', path_params={'order_id':'order-1'}, body={'order_lines':[{'id':'line-1','accepted':True}]})
        self.assertEqual(self.sent, [])
        self.g.execute(plan['plan_id'])
        replay = self.g.execute(plan['plan_id'])
        self.assertTrue(replay['already_executed'])
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0].url.host, 'tergpl-prod.mirakl.net')

    def test_read_cannot_write(self):
        with self.assertRaises(ValueError):
            self.g.read('OF01')
        self.assertEqual(self.sent, [])

    def test_redirect_is_stopped(self):
        seen = []
        def respond(request):
            seen.append(request)
            return httpx.Response(302, headers={'location':'https://example.com/'})
        self.g.transport = httpx.MockTransport(respond)
        with self.assertRaises(RuntimeError):
            self.g.read('OF21')
        self.assertEqual(len(seen), 1)

    def test_compressed_json_redaction(self):
        payload = gzip.compress(json.dumps({'message':'PRIVATE_MEDIAEXPERT_KEY','offers':[]}).encode())
        self.g.transport = httpx.MockTransport(lambda request: httpx.Response(200,
            headers={'content-encoding':'gzip','content-type':'application/json'}, content=payload))
        r = self.g.read('OF21')
        self.assertNotIn('PRIVATE_MEDIAEXPERT_KEY', json.dumps(r))
        self.assertEqual(r['data']['offers'], [])

    def test_connect_confirms_identity_before_saving(self):
        class MemoryVault:
            def __init__(self):
                from threading import RLock
                self.lock = RLock()
                self.data = {}
            def load(self):return self.data
            def save(self, value):self.data = value
        with patch('oms.integrations.mediaexpert.config.Vault', return_value=MemoryVault()):
            a = Accounts()
            transport = httpx.MockTransport(lambda req: httpx.Response(200,json={'shop_id':4213,'shop_name':'ONOPLUS'}))
            with self.assertRaises(ValueError):
                a.connect('TEST_KEY', shop_id=999, transport=transport)
            self.assertEqual(a.list(), [])
            result = a.connect('TEST_KEY', transport=transport)
            self.assertEqual(result[0]['shop_id'],4213)
            self.assertNotIn('TEST_KEY',json.dumps(result))


if __name__ == '__main__':
    unittest.main()
