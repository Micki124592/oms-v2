import copy
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs

try:
    import httpx
    from oms.integrations.aliexpress.core import Gateway,signature,ROOT
except ModuleNotFoundError:
    Gateway=None


class MemoryVault:
    def __init__(self,state):self.state=state;self.lock=threading.RLock()
    def load(self):return copy.deepcopy(self.state)
    def save(self,state):self.state=copy.deepcopy(state)


class FakeAccounts:
    def __init__(self):
        self.a={'app_key':'123','app_secret':'PRIVATE_SECRET','access_token':'PRIVATE_ACCESS','refresh_token':'PRIVATE_REFRESH',
                'expires_at':None,'redirect_uri':'https://callback.example.test/callback','shop_id':12345}
        self.vault=MemoryVault({'accounts':{'aliexpress':self.a}})
    def get(self,alias='aliexpress'):return self.vault.load()['accounts'][alias]
    def list(self):return [{'alias':'aliexpress','configured':True}]
    def save_token(self,alias,data):
        state=self.vault.load();state['accounts'][alias].update(access_token=data['access_token'],refresh_token=data.get('refresh_token','PRIVATE_REFRESH'));self.vault.save(state)
    def save_profile(self,alias,data):pass


@unittest.skipIf(Gateway is None,'Install optional MCP dependencies.')
class AliExpressMcpTests(unittest.TestCase):
    def setUp(self):
        temp_root=ROOT/'data'/'test-temp';temp_root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=temp_root);self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.sent=[];self.accounts=FakeAccounts()
        def respond(req):
            self.sent.append(req)
            return httpx.Response(200,json={'result':{'success':True,'product_count':0}})
        self.g=Gateway(self.accounts,self.root,httpx.MockTransport(respond))

    def test_legacy_sync_signature_vector(self):
        params={'access_token':'token','app_key':'123','method':'aliexpress.solution.product.list.get','timestamp':'1700000000000','sign_method':'sha256'}
        self.assertEqual(signature(params,'secret'),'F1DE1B3004D1A114DED15284EDDE8F7726E931A4E37D584F1A7D13C06C2F2ECD')

    def test_auth_signature_vector(self):
        params={'app_key':'123','code':'abc','timestamp':'1700000000000','sign_method':'sha256'}
        self.assertEqual(signature(params,'secret','/auth/token/create'),'06F3A1FEAD2A790B5C902CF472932BA1ADF397293A86A91661E6066260DCC88C')

    def test_products_encode_nested_json_and_no_secret_in_url(self):
        r=self.g.products(page_size=1)
        self.assertTrue(r['business_success'])
        req=self.sent[0];self.assertEqual(str(req.url),'https://api-sg.aliexpress.com/sync')
        payload=parse_qs(req.content.decode())
        query=json.loads(payload['aeop_a_e_product_list_query'][0])
        self.assertEqual(query['page_size'],1)
        self.assertEqual(payload['access_token'],['PRIVATE_ACCESS'])
        self.assertNotIn('PRIVATE_ACCESS',json.dumps(r))

    def test_rejects_system_override_and_unknown_read(self):
        with self.assertRaises(ValueError):self.g.read('aliexpress.solution.product.info.get',{'product_id':1,'app_key':'other'})
        with self.assertRaises(ValueError):self.g.read('aliexpress.unverified.delete.get',{})
        with self.assertRaises(ValueError):self.g.prepare('https://evil.test',{})
        self.assertEqual(self.sent,[])

    def test_prepare_local_execute_once(self):
        plan=self.g.prepare('aliexpress.solution.batch.product.inventory.update',{'mutiple_product_update_list':[{'product_id':1}]})
        self.assertEqual(self.sent,[])
        self.g.execute(plan['plan_id'])
        self.assertTrue(self.g.execute(plan['plan_id'])['already_executed'])
        self.assertEqual(len(self.sent),1)

    def test_plan_modification_blocks_send(self):
        p=self.g.prepare('aliexpress.solution.product.edit',{'product_id':123})
        path=self.root/'plans'/(p['plan_id']+'.json')
        data=json.loads(path.read_text(encoding='utf8'));data['request']['params']['product_id']=999;path.write_text(json.dumps(data))
        with self.assertRaises(ValueError):self.g.execute(p['plan_id'])
        self.assertEqual(self.sent,[])

    def test_uncertain_write_not_retried(self):
        calls=[]
        def timeout(req):
            calls.append(req);raise httpx.ReadTimeout('private details',request=req)
        self.g.transport=httpx.MockTransport(timeout)
        p=self.g.prepare('aliexpress.solution.product.edit',{'product_id':123})
        with self.assertRaises(RuntimeError):self.g.execute(p['plan_id'])
        with self.assertRaises(RuntimeError):self.g.execute(p['plan_id'])
        self.assertEqual(len(calls),1)

    def test_error_codes_preserved_and_secrets_redacted(self):
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'error_response':{'code':'15','msg':'PRIVATE_ACCESS PRIVATE_SECRET PRIVATE_REFRESH'}}))
        r=self.g.product('123')
        self.assertTrue(r['api_error']);self.assertEqual(r['data']['error_response']['code'],'15')
        self.assertNotIn('PRIVATE_',json.dumps(r))

    def test_business_failure_not_called_success(self):
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'result':{'success':False,'error_code':'BAD_SKU'}}))
        r=self.g.product('123')
        self.assertTrue(r['transport_success']);self.assertFalse(r['business_success'])

    def test_refresh_persisted_without_secret_output(self):
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'access_token':'NEW_PRIVATE_ACCESS','refresh_token':'NEW_PRIVATE_REFRESH','expires_in':3600}))
        r=self.g.refresh()
        self.assertTrue(r['success'])
        self.assertEqual(self.accounts.get()['access_token'],'NEW_PRIVATE_ACCESS')
        self.assertNotIn('NEW_PRIVATE',json.dumps(r))

    def test_redirect_blocked(self):
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(302,headers={'Location':'https://evil.test'}))
        with self.assertRaises(RuntimeError):self.g.product('123')

    def test_callback_state_and_account_identity(self):
        self.g.connect()
        with self.assertRaises(ValueError):self.g.complete_connection('https://callback.example.test/callback?state=wrong&code=abc')
        with self.assertRaises(ValueError):self.g.complete_connection('https://evil.test/callback?state=wrong&code=abc')
        self.assertEqual(self.sent,[])

    def test_callback_other_shop_does_not_replace_token(self):
        self.g.connect();a=self.accounts.get();state=a['pending_auth']['state']
        replies=iter([{'access_token':'OTHER_ACCESS','expires_in':3600},{'shop_id':99999}])
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(200,json=next(replies)))
        with self.assertRaises(ValueError):self.g.complete_connection('https://callback.example.test/callback?state='+state+'&code=abc')
        self.assertEqual(self.accounts.get()['access_token'],'PRIVATE_ACCESS')
