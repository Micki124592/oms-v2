from oms.config import WORKSPACE
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    import httpx
    from oms.integrations.empik.gateway import Gateway, Registry, digest, save
    from oms.integrations.empik.config import WORKSPACE, validate_base_url
except ModuleNotFoundError:
    Gateway = None


class FakeAccounts:
    def get(self, alias='empik'):
        if alias!='empik':raise ValueError('unknown account')
        return {'base_url':'https://marketplace.empik.com/api','shop_id':5620,'api_key':'PRIVATE_TEST_KEY'}


@unittest.skipIf(Gateway is None, 'Install optional MCP dependencies.')
class EmpikMcpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry=Registry()

    def setUp(self):
        temp_root=WORKSPACE/'data'/'test-temp'
        temp_root.mkdir(parents=True,exist_ok=True)
        self.temp=tempfile.TemporaryDirectory(dir=temp_root)
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.sent=[]
        def respond(request):
            self.sent.append(request)
            return httpx.Response(200,json={'offers':[],'total_count':0})
        self.g=Gateway(FakeAccounts(),self.registry,self.root,httpx.MockTransport(respond))

    def test_complete_catalogue_and_refs(self):
        self.assertEqual(len(self.registry.operations),130)
        self.assertEqual(self.registry.operation('OR28')['method'],'PUT')
        self.assertEqual(self.registry.operation('P41')['request_body'].keys(),{'multipart/form-data'})
        self.assertEqual(self.registry.list(method='GET')['count'],79)

    def test_read_scoped_and_paginated_parameters(self):
        r=self.g.read('OF21',query={'max':1})
        self.assertTrue(r['success'])
        self.assertEqual(self.sent[0].url.params['shop_id'],'5620')
        self.assertEqual(self.sent[0].headers['Authorization'],'PRIVATE_TEST_KEY')
        self.assertNotIn('PRIVATE_TEST_KEY',json.dumps(r))

    def test_rejects_other_shop_and_path_escape(self):
        with self.assertRaises(ValueError):self.g.read('OF21',query={'shop_id':123})
        with self.assertRaises(ValueError):self.g.read('OR12',path_params={'order_id':'../offers'})
        with self.assertRaises(ValueError):self.g.read('OR23',path_params={'order_id':'order1'})
        self.assertEqual(self.sent,[])

    def test_rejects_credential_exfiltration_host(self):
        for url in ['https://evil.test/api','http://marketplace.empik.com/api','https://marketplace.empik.com@evil.test/api','https://marketplace.empik.com/api/../other']:
            with self.assertRaises(ValueError):validate_base_url(url)

    def test_prepare_is_local_and_validates_body(self):
        p=self.g.prepare('OR23',path_params={'order_id':'order1'},body={'tracking_number':'123'})
        self.assertEqual(p['status'],'prepared_not_sent')
        self.assertEqual(self.sent,[])
        with self.assertRaises(ValueError):self.g.prepare('OF24',body={'offers':[{'shop_sku':'a'}]})

    def test_execute_sends_once_even_if_called_twice(self):
        p=self.g.prepare('OR23',path_params={'order_id':'order1'},body={'tracking_number':'123'})
        self.g.execute(p['plan_id'])
        self.assertTrue(self.g.execute(p['plan_id'])['already_executed'])
        self.assertEqual(len(self.sent),1)

    def test_plan_tampering_does_not_send(self):
        p=self.g.prepare('OR23',path_params={'order_id':'order1'},body={'tracking_number':'123'})
        path=self.root/'plans'/(p['plan_id']+'.json')
        stored=json.loads(path.read_text(encoding='utf8'))
        stored['request']['path']='@evil.test/api/orders'
        stored['sha256']=digest(stored['request'])
        save(path,stored)
        with self.assertRaises(ValueError):self.g.execute(p['plan_id'])
        self.assertEqual(self.sent,[])

    def test_changed_upload_blocked(self):
        file=self.root/'offers.csv';file.write_text('sku;quantity\na;1\n')
        p=self.g.prepare('OF01',body={'import_mode':'NORMAL'},files=[{'field':'file','path':str(file)}])
        file.write_text('sku;quantity\na;0\n')
        with self.assertRaises(ValueError):self.g.execute(p['plan_id'])
        self.assertEqual(self.sent,[])

    def test_multipart_contains_original_file_and_fields(self):
        file=self.root/'offers.csv';file.write_text('sku;quantity\na;1\n')
        p=self.g.prepare('OF01',body={'import_mode':'NORMAL'},files=[{'field':'file','path':str(file)}])
        self.g.execute(p['plan_id'])
        body=self.sent[0].content
        self.assertIn(b'sku;quantity',body)
        self.assertIn(b'NORMAL',body)
        self.assertIn('multipart/form-data',self.sent[0].headers['Content-Type'])

    def test_uncertain_write_never_retried(self):
        calls=[]
        def timeout(request):
            calls.append(request)
            raise httpx.ReadTimeout('timeout',request=request)
        self.g.transport=httpx.MockTransport(timeout)
        p=self.g.prepare('OR23',path_params={'order_id':'order1'},body={'tracking_number':'123'})
        with self.assertRaises(RuntimeError):self.g.execute(p['plan_id'])
        with self.assertRaises(RuntimeError):self.g.execute(p['plan_id'])
        self.assertEqual(len(calls),1)

    def test_redirect_does_not_forward_api_key(self):
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(302,headers={'Location':'https://evil.test'}))
        with self.assertRaises(RuntimeError):self.g.read('OF21')

    def test_binary_report_saved(self):
        self.g.transport=httpx.MockTransport(lambda req:httpx.Response(200,content=b'col;error\na;bad',headers={'Content-Type':'text/csv'}))
        r=self.g.read('OF03',path_params={'import':123})
        self.assertTrue(Path(r['file']).is_file())
        self.assertEqual(Path(r['file']).read_bytes(),b'col;error\na;bad')

    def test_external_export_does_not_receive_api_key(self):
        rid='a'*32
        save(self.root/'receipts'/(rid+'.json'),{'operation_id':'OF53','success':True,'account':'empik','data':{
            'status':'COMPLETED','urls':['https://storage.example.test/export.zip?signature=value']}})
        self.g.transport=httpx.MockTransport(lambda req:(self.sent.append(req) or httpx.Response(200,content=b'ZIP',headers={'Content-Type':'application/zip'})))
        with patch.object(Gateway,'_public_url',side_effect=lambda url:__import__('urllib.parse',fromlist=['urlsplit']).urlsplit(url)):
            r=self.g.download_export(rid)
        self.assertNotIn('Authorization',self.sent[0].headers)
        self.assertEqual(Path(r['file']).read_bytes(),b'ZIP')

    def test_private_export_destination_is_blocked(self):
        addresses=[(2,1,6,'',('127.0.0.1',443))]
        with patch('oms.integrations.empik.gateway.socket.getaddrinfo',return_value=addresses):
            with self.assertRaises(ValueError):Gateway._public_url('https://storage.example.test/file.zip')
        with self.assertRaises(ValueError):Gateway._public_url('http://storage.example.test/file.zip')

    def test_read_all_offset_and_partial_limit(self):
        def respond(req):
            offset=int(req.url.params.get('offset','0'))
            return httpx.Response(200,json={'offers':[{'id':offset+1}],'total_count':2})
        self.g.transport=httpx.MockTransport(respond)
        r=self.g.read_all('OF21','offers',query={'max':1})
        self.assertEqual(r['count'],2);self.assertTrue(r['complete'])
        r=self.g.read_all('OF21','offers',query={'max':1},max_pages=1)
        self.assertFalse(r['complete']);self.assertEqual(r['next_query']['offset'],1)
