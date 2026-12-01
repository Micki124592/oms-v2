import json
import tempfile
import time
import unittest
from pathlib import Path
from threading import RLock
from unittest.mock import patch

import httpx
from oms.integrations.vonhalsky.config import Accounts, ROOT, TOKEN_URL
from oms.integrations.vonhalsky.gateway import Gateway, Registry

ORG='415bed39-34f5-4d25-abe7-2be62f3ebfe4'


class FakeAccounts:
    organization_id=ORG
    refreshes=0
    def get(self, alias='vonhalsky'):
        if alias!='vonhalsky':raise ValueError('unknown account')
        return {'organization_id':self.organization_id,'shop_id':self.organization_id,
                'base_url':'https://api.inpost-group.com/inpsa','client_id':'application',
                'client_secret':'SECRET_PRIVATE','access_token':'TOKEN_PRIVATE','api_key':'Bearer TOKEN_PRIVATE'}
    def ensure_token(self,alias):self.refreshes+=1


class VonHalskyTests(unittest.TestCase):
    def setUp(self):
        folder=ROOT/'data'/'test-temp';folder.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=folder);self.addCleanup(self.temp.cleanup)
        self.sent=[];self.accounts=FakeAccounts()
        def respond(req):
            self.sent.append(req)
            return httpx.Response(200,json={'page':{'total':0,'limit':30,'offset':0},'data':[]})
        self.g=Gateway(self.accounts,root=Path(self.temp.name),transport=httpx.MockTransport(respond))

    def test_catalogue_and_fixed_production_host(self):
        self.assertEqual(len(self.g.registry.operations),64)
        self.assertEqual(self.g.registry.list(method='GET')['count'],36)
        r=self.g.read('getOffersV1',query={'limit':1})
        req=self.sent[0]
        self.assertEqual(req.url.host,'api.inpost-group.com')
        self.assertEqual(req.url.path,'/inpsa/v1/organizations/'+ORG+'/offers')
        self.assertEqual(req.headers['authorization'],'Bearer TOKEN_PRIVATE')
        self.assertNotIn('TOKEN_PRIVATE',json.dumps(r))

    def test_cent_precision_accepts_decimal_price_without_float_roundoff(self):
        self.g.registry.validate('components/schemas/Money',{'amount':64.99,'currency':'PLN'},'price')
        with self.assertRaises(ValueError):
            self.g.registry.validate('components/schemas/Money',{'amount':64.991,'currency':'PLN'},'price')

    def test_organization_bound_to_account(self):
        with self.assertRaises(ValueError):
            self.g.read('getOffersV1',path_params={'organizationId':'another'})
        self.accounts.organization_id=None
        with self.assertRaises(ValueError):self.g.read('getOffersV1')
        # Shared dictionaries remain available without an organization.
        self.g.read('getCategoriesV1')
        self.assertEqual(len(self.sent),1)

    def plan(self):
        return self.g.prepare('postOffersCloseByOfferIdV1',path_params={'offerId':'offer1'})

    def test_prepare_does_not_authenticate_or_send(self):
        p=self.plan()
        self.assertEqual(self.accounts.refreshes,0)
        self.assertEqual(self.sent,[])
        self.assertNotIn('TOKEN_PRIVATE',json.dumps(p))
        self.assertNotIn('SECRET_PRIVATE',json.dumps(p))

    def test_write_once_and_read_rejects_writes(self):
        with self.assertRaises(ValueError):self.g.read('postOffersV1')
        p=self.plan();self.g.execute(p['plan_id']);r=self.g.execute(p['plan_id'])
        self.assertTrue(r['already_executed'])
        self.assertEqual(len(self.sent),1)
        self.assertEqual(self.sent[0].method,'POST')

    def test_changed_organization_rejects_plan(self):
        p=self.plan();self.accounts.organization_id='another'
        with self.assertRaises(ValueError):self.g.execute(p['plan_id'])
        self.assertEqual(self.sent,[])

    def test_unknown_write_outcome_not_retried(self):
        calls=[]
        def timeout(req):
            calls.append(req);raise httpx.ReadTimeout('private request details',request=req)
        self.g.transport=httpx.MockTransport(timeout);p=self.plan()
        with self.assertRaises(RuntimeError):self.g.execute(p['plan_id'])
        with self.assertRaises(RuntimeError):self.g.execute(p['plan_id'])
        self.assertEqual(len(calls),1)

    def test_json_merge_patch_and_input_validation(self):
        p=self.g.prepare('patchOffersByIdV1',path_params={'offerId':'offer1'},body={})
        self.assertEqual(p['request']['content_type'],'application/merge-patch+json')
        self.g.execute(p['plan_id'])
        self.assertEqual(self.sent[0].headers['content-type'],'application/merge-patch+json')
        with self.assertRaises(ValueError):self.g.read('getOffersV1',query={'limit':31})
        with self.assertRaises(ValueError):self.g.read('getOffersByIdV1',path_params={'offerId':'../orders'})

    def test_multipart_upload(self):
        pth=self.g.root/'manual.pdf';pth.write_bytes(b'%PDF-test')
        p=self.g.prepare('postOffersAttachmentsByOfferIdV1',path_params={'offerId':'offer1'},
            query={'attachmentType':'MANUAL'},files=[{'field':'file','path':str(pth)}])
        self.assertEqual(self.sent,[])
        self.g.execute(p['plan_id'])
        self.assertIn('multipart/form-data',self.sent[0].headers['content-type'])
        self.assertIn(b'%PDF-test',self.sent[0].content)

    def test_pagination_export_complete_and_partial(self):
        requests=[];pages=[{'data':[{'id':'a'}],'page':{'total':2}},
                          {'data':[{'id':'b'}],'page':{'total':2}}]
        def respond(req):
            requests.append(req);return httpx.Response(200,json=pages.pop(0))
        self.g.transport=httpx.MockTransport(respond)
        result=self.g.read_all('getOffersV1',query={'limit':1})
        self.assertTrue(result['complete']);self.assertEqual(result['count'],2)
        self.assertEqual(requests[1].url.params['offset'],'1')
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(200,json={'data':[{'id':'a'}],'page':{'total':2}}))
        result=self.g.read_all('getOrdersV1',query={'limit':1},max_pages=1)
        self.assertFalse(result['complete']);self.assertEqual(result['next_query']['offset'],1)

    def test_redirect_blocked_and_secret_redacted(self):
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(302,headers={'location':'https://example.com/'}))
        with self.assertRaises(RuntimeError):self.g.read('getCategoriesV1')
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(400,json={'message':'TOKEN_PRIVATE SECRET_PRIVATE'}))
        r=self.g.read('getCategoriesV1')
        self.assertNotIn('TOKEN_PRIVATE',json.dumps(r));self.assertNotIn('SECRET_PRIVATE',json.dumps(r))


class MemoryVault:
    def __init__(self):
        self.lock=RLock()
        self.data={'accounts':{'vonhalsky':{'environment':'prod','client_id':'application',
                   'client_secret':'SECRET_PRIVATE','access_token':'expired','expires_at':0}}}
    def load(self):return self.data
    def save(self,value):self.data=value


class VonHalskyAuthTests(unittest.TestCase):
    def test_expiry_refresh_uses_fixed_form_endpoint_and_caches_token(self):
        requests=[]
        def respond(req):
            requests.append(req)
            return httpx.Response(200,json={'access_token':'newtoken','token_type':'Bearer','expires_in':300,'scope':'openid'})
        with patch('oms.integrations.vonhalsky.config.Vault',return_value=MemoryVault()):
            a=Accounts(httpx.MockTransport(respond))
            self.assertEqual(a.get()['access_token'],'expired')
            self.assertEqual(requests,[])
            a.ensure_token();a.ensure_token()
            self.assertEqual(len(requests),1)
            self.assertEqual(str(requests[0].url),TOKEN_URL)
            self.assertIn(b'client_secret=SECRET_PRIVATE',requests[0].content)
            self.assertNotIn('authorization',requests[0].headers)
            self.assertNotIn('SECRET_PRIVATE',json.dumps(a.list()))
            self.assertGreater(a.get()['expires_at'],time.time()+200)

    def test_token_redirect_is_not_followed(self):
        requests=[]
        def respond(req):
            requests.append(req);return httpx.Response(302,headers={'location':'https://example.com/'})
        with patch('oms.integrations.vonhalsky.config.Vault',return_value=MemoryVault()):
            a=Accounts(httpx.MockTransport(respond))
            with self.assertRaises(RuntimeError):a.ensure_token()
            self.assertEqual(len(requests),1)


if __name__=='__main__':unittest.main()
