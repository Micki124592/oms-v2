import json
import tempfile
import unittest
from pathlib import Path

import httpx
from oms.integrations.erli.config import ROOT
from oms.integrations.erli.gateway import Gateway, Registry


class FakeAccounts:
    key = 'PRIVATE_ERLI_KEY'
    def get(self, account):
        if account != 'erli':
            raise ValueError('unknown account')
        return {'api_key': self.key}
    def remember_shop(self, account, data):
        self.shop = data


class ErliTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = Registry()

    def setUp(self):
        folder = ROOT/'data'/'test-temp'
        folder.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=folder)
        self.addCleanup(self.temp.cleanup)
        self.sent = []
        self.accounts = FakeAccounts()
        def respond(request):
            self.sent.append(request)
            return httpx.Response(200, json={'id': 123, 'name': 'test', 'markets': ['pl'], 'scopes': ['product:read']})
        self.g = Gateway(self.accounts, self.registry, Path(self.temp.name), httpx.MockTransport(respond))
        self.g._throttle = lambda account: None

    def test_catalogue_classification(self):
        self.assertEqual(len(self.registry.operations), 84)
        self.assertEqual(sum(o['read_only'] for o in self.registry.operations.values()), 44)
        for oid in ['post_products_search', 'post_orders_search', 'post_commissions_estimate', 'post_billing_company_entries']:
            self.assertTrue(self.registry.operation(oid)['read_only'])
        for oid in ['post_orders_changes_mark_read', 'post_hooks_checkBuyability_run', 'post_products_externalId_discount']:
            self.assertFalse(self.registry.operation(oid)['read_only'])
            with self.assertRaises(ValueError):
                self.g.read(oid, 'erli')
        self.assertEqual(self.sent, [])

    def test_auth_fixed_host_profile_and_no_key_in_receipt(self):
        result = self.g.read('get_me', 'erli')
        request = self.sent[0]
        self.assertEqual(str(request.url), 'https://erli.pl/svc/shop-api/me')
        self.assertEqual(request.headers['authorization'], 'Bearer PRIVATE_ERLI_KEY')
        self.assertIn('OMS-v2-Erli', request.headers['user-agent'])
        self.assertNotIn('PRIVATE_ERLI_KEY', json.dumps(result))
        self.assertEqual(self.accounts.shop['id'], 123)
        self.assertIsNone(result['business_success'])

    def test_market_header_validated(self):
        self.g.read('post_products_search', 'erli', headers={'X-ERLI-MARKET': 'de'})
        self.assertEqual(self.sent[0].headers['x-erli-market'], 'de')
        for headers in [{'Authorization': 'bad'}, {'X-ERLI-MARKET': 'hu'}]:
            with self.assertRaises(ValueError):
                self.g.read('post_products_search', 'erli', headers=headers)
        with self.assertRaises(ValueError):
            self.g.read('get_me', 'erli', headers={'X-ERLI-MARKET': 'pl'})

    def test_parameters_and_body_schema(self):
        with self.assertRaises(ValueError):
            self.g.read('post_products_search', 'erli', body={'pagination': {'limit': 201}})
        with self.assertRaises(ValueError):
            self.g.read('get_products_externalId', 'erli', path_params={'externalId': '../me'})
        with self.assertRaises(ValueError):
            self.g.read('get_me', 'erli', query={'token': 'secret'})
        self.assertEqual(self.sent, [])

    def test_campaign_date_schema_from_official_spec(self):
        self.g.read('get_campaigns_campaigns_summary', 'erli', query={'startDate':'2026-11-01','endDate':'2026-11-06'})
        self.assertEqual(self.sent[0].url.params['startDate'], '2026-11-01')

    def plan(self):
        return self.g.prepare('patch_products_externalId', 'erli', {'stock': 12}, {'externalId': 'abc'}, headers={'X-ERLI-MARKET': 'pl'})

    def test_prepare_is_local_and_execute_once(self):
        plan = self.plan()
        self.assertEqual(self.sent, [])
        self.assertNotIn('PRIVATE_ERLI_KEY', json.dumps(plan))
        result = self.g.execute(plan['plan_id'])
        replay = self.g.execute(plan['plan_id'])
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0].method, 'PATCH')
        self.assertEqual(json.loads(self.sent[0].content), {'stock': 12})
        self.assertTrue(replay['already_executed'])
        self.assertEqual(result['receipt_id'], replay['receipt_id'])

    def test_tampered_plan_rejected(self):
        plan = self.plan()
        path = self.g.root/'plans'/(plan['plan_id']+'.json')
        saved = json.loads(path.read_text(encoding='utf8'))
        saved['request']['body']['stock'] = 999
        path.write_text(json.dumps(saved), encoding='utf8')
        with self.assertRaises(ValueError):
            self.g.execute(plan['plan_id'])
        self.assertEqual(self.sent, [])

    def test_rotated_key_prevents_execution(self):
        plan = self.plan()
        self.accounts.key = 'NEW_PRIVATE_KEY'
        with self.assertRaises(ValueError):
            self.g.execute(plan['plan_id'])
        self.assertEqual(self.sent, [])

    def test_uncertain_write_is_not_retried(self):
        plan = self.plan()
        attempts = []
        def timeout(request):
            attempts.append(request)
            raise httpx.ReadTimeout('private details', request=request)
        self.g.transport = httpx.MockTransport(timeout)
        with self.assertRaises(RuntimeError):
            self.g.execute(plan['plan_id'])
        with self.assertRaises(RuntimeError):
            self.g.execute(plan['plan_id'])
        self.assertEqual(len(attempts), 1)

    def test_redirect_does_not_forward_key(self):
        requests = []
        def redirect(request):
            requests.append(request)
            return httpx.Response(302, headers={'Location': 'https://example.com/leak'})
        self.g.transport = httpx.MockTransport(redirect)
        with self.assertRaises(RuntimeError):
            self.g.read('get_me', 'erli')
        self.assertEqual(len(requests), 1)

    def test_orders_cursor_and_complete_export(self):
        pages = [[{'id': '1x1', 'updated': 'same', 'cursor': '123;1x1'},
                  {'id': '1x2', 'updated': 'same', 'cursor': '123;1x2'}], []]
        requests = []
        def respond(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json=pages.pop(0))
        self.g.transport = httpx.MockTransport(respond)
        result = self.g.read_all('post_orders_search', 'erli')
        self.assertTrue(result['complete'])
        self.assertEqual(result['count'], 2)
        self.assertEqual(requests[1]['pagination']['after'], '123;1x2')

    def test_partial_export_keeps_next_body(self):
        self.g.transport = httpx.MockTransport(lambda req: httpx.Response(200, json=[{'externalId': 'abc'}]))
        result = self.g.read_all('post_products_search', 'erli', max_pages=1)
        self.assertFalse(result['complete'])
        self.assertEqual(result['next_body']['pagination']['after'], 'abc')
        with self.assertRaises(ValueError):
            self.g.read_all('post_orders_changes_search', 'erli')

    def test_api_error_and_scrubbed_response(self):
        self.g.transport = httpx.MockTransport(lambda req: httpx.Response(403, json={'message': 'PRIVATE_ERLI_KEY', 'accessToken': 'other'}))
        result = self.g.read('get_me', 'erli')
        self.assertFalse(result['transport_success'])
        self.assertFalse(result['business_success'])
        self.assertNotIn('PRIVATE_ERLI_KEY', json.dumps(result))
        self.assertNotIn('other', json.dumps(result))


if __name__ == '__main__':
    unittest.main()
