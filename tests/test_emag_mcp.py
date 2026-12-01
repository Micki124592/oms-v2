import json
import tempfile
import unittest
from pathlib import Path

try:
    import httpx
    from oms.integrations.emag.config import ROOT,MARKETS
    from oms.integrations.emag.gateway import Gateway,Registry
except ModuleNotFoundError:
    Gateway=None


class FakeAccounts:
    def get(self,market):
        if market not in ['ro','bg','hu']:raise ValueError('invalid market')
        return {'username':'seller@example.test','password':'PRIVATE_PASSWORD'}


@unittest.skipIf(Gateway is None,'Install optional MCP dependencies.')
class EmagMcpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.registry=Registry()

    def setUp(self):
        folder=ROOT/'data'/'test-temp';folder.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=folder);self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.sent=[]
        def respond(req):
            self.sent.append(req);return httpx.Response(200,json={'isError':False,'messages':[],'results':[]})
        self.g=Gateway(FakeAccounts(),self.registry,self.root,httpx.MockTransport(respond))
        self.g._throttle=lambda market:None

    def test_all_operations_and_market_currencies(self):
        self.assertEqual(len(self.registry.operations),41)
        self.assertEqual(MARKETS['bg']['currency'],'EUR')
        self.assertEqual(self.registry.data['version'],'4.5.2')

    def test_post_read_is_readonly_and_acknowledge_is_not(self):
        self.assertTrue(self.registry.operation('readOrders')['read_only'])
        self.assertFalse(self.registry.operation('acknowledgeOrder')['read_only'])
        with self.assertRaises(ValueError):self.g.read('saveOffer','ro',body={'data':[{'id':1}]})
        self.assertEqual(self.sent,[])

    def test_correct_host_on_each_market(self):
        for market,host in [('ro','marketplace-api.emag.ro'),('bg','marketplace-api.emag.bg'),('hu','marketplace-api.emag.hu')]:
            r=self.g.read('countProductOffers',market)
            self.assertEqual(self.sent[-1].url.host,host)
            self.assertEqual(self.sent[-1].method,'POST')
            self.assertTrue(r['business_success'])
            self.assertNotIn('PRIVATE_PASSWORD',json.dumps(r))

    def test_invalid_market_and_injected_id_blocked(self):
        with self.assertRaises(ValueError):self.g.read('countProductOffers','pl')
        with self.assertRaises(ValueError):self.g.read('readCampaignProductBadgeTimeline','ro',path_params={'extId':'../order'})
        self.assertEqual(self.sent,[])

    def test_prefix_normalized_once(self):
        self.g.read('readInvoiceCategories','ro',body={})
        self.assertEqual(self.sent[0].url.path,'/api-3/invoice/categories')
        self.assertNotIn('/api-3/api-3',str(self.sent[0].url))

    def test_bulk_size_and_wrong_body_blocked(self):
        with self.assertRaises(ValueError):self.g.prepare('saveOffer','ro',{'data':[{'id':i} for i in range(1,52)]})
        with self.assertRaises(ValueError):self.g.prepare('saveOffer','ro',{'data':[{'status':2}]})
        self.assertEqual(self.sent,[])

    def test_prepare_local_execute_once(self):
        p=self.g.prepare('saveOffer','hu',{'data':[{'id':1,'status':0}]})
        self.assertEqual(self.sent,[])
        r=self.g.execute(p['plan_id']);self.assertEqual(r['market'],'hu')
        self.assertTrue(self.g.execute(p['plan_id'])['already_executed'])
        self.assertEqual(len(self.sent),1)

    def test_doc_error_does_not_cause_retry(self):
        self.g.transport=httpx.MockTransport(lambda req:(self.sent.append(req) or httpx.Response(200,json={'isError':True,'errors':['Documentation error'],'results':[]})))
        p=self.g.prepare('saveOffer','bg',{'data':[{'id':1,'status':0}]})
        r=self.g.execute(p['plan_id']);self.assertFalse(r['business_success'])
        self.g.execute(p['plan_id']);self.assertEqual(len(self.sent),1)

    def test_timeout_blocks_duplicate_write(self):
        def fail(req):
            self.sent.append(req);raise httpx.ReadTimeout('timeout',request=req)
        self.g.transport=httpx.MockTransport(fail)
        p=self.g.prepare('saveOffer','ro',{'data':[{'id':1,'status':0}]})
        with self.assertRaises(RuntimeError):self.g.execute(p['plan_id'])
        with self.assertRaises(RuntimeError):self.g.execute(p['plan_id'])
        self.assertEqual(len(self.sent),1)

    def test_redirect_does_not_forward_auth(self):
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(302,headers={'Location':'https://evil.test'}))
        with self.assertRaises(RuntimeError):self.g.read('countProductOffers','ro')

    def test_pdf_saved_without_json_parsing_failure(self):
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(200,content=b'%PDF-1.4 TEST',headers={'Content-Type':'application/pdf'}))
        r=self.g.read('readAWBPDF','bg',query={'emag_id':1})
        self.assertEqual(Path(r['file']).read_bytes(),b'%PDF-1.4 TEST')

    def test_pagination_collects_all_and_flags_partial(self):
        def respond(req):
            page=json.loads(req.content)['currentPage']
            return httpx.Response(200,json={'isError':False,'results':[{'id':page}] if page<3 else []})
        self.g.transport=httpx.MockTransport(respond)
        r=self.g.read_all('readProductOffers','ro',{'itemsPerPage':1})
        self.assertEqual(r['count'],2);self.assertTrue(r['complete'])
        r=self.g.read_all('readProductOffers','ro',{'itemsPerPage':1},max_pages=1)
        self.assertFalse(r['complete']);self.assertEqual(r['next_body']['currentPage'],2)

    def test_plan_modification_stopped(self):
        p=self.g.prepare('saveOffer','ro',{'data':[{'id':1,'status':0}]})
        path=self.root/'plans'/(p['plan_id']+'.json')
        value=json.loads(path.read_text(encoding='utf8'));value['request']['market']='hu';path.write_text(json.dumps(value))
        with self.assertRaises(ValueError):self.g.execute(p['plan_id'])
        self.assertEqual(self.sent,[])
