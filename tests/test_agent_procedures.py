import asyncio
from copy import deepcopy
import json
import io
import os
from pathlib import Path
import tempfile
import unittest
import contextlib
from unittest.mock import patch

from oms.agent.contracts import check_answer, expected, parse_proposal, validate_input
from oms.agent.execution import check_scope, execute
from oms.agent.memory import instructions, load_procedure
from oms.agent.runner import make_context, run_task, main as task_main
from oms.server import build_server


class ProcedureTests(unittest.TestCase):
    def test_cost_unknown_zero_and_negative_profit(self):
        base = {'basis': 'net', 'currency': 'PLN', 'revenue': '100', 'purchase_cost': None,
                'commission': '10', 'delivery': '5'}
        self.assertEqual(expected('profit_net', base), {'profit': None, 'missing': ['purchase_cost']})
        wrong = {'profit': '85.00', 'missing': ['purchase_cost']}
        self.assertEqual(check_answer('profit_net', base, wrong)['status'], 'REJECTED')
        for cost, amount in [('85', '0.00'), ('90', '-5.00'), ('0', '85.00'), ('85,01', '-0.01')]:
            self.assertEqual(expected('profit_net', dict(base, purchase_cost=cost))['profit'], amount)
        with self.assertRaises(Exception):
            validate_input('profit_net', dict(base, basis='gross'))
        with self.assertRaises(Exception):
            validate_input('profit_net', dict(base, purchase_cost=True))

    def test_unique_ids_pages_failures_and_unknown_total(self):
        data = {'expected_total': 4, 'expected_pages': 2, 'pages': [
            {'page': 0, 'ids': ['001', '2'], 'error': None},
            {'page': 1, 'ids': ['2', '3'], 'error': None}]}
        result = expected('unique_offers', data)
        self.assertEqual(result['ids'], ['001', '2', '3'])
        self.assertFalse(result['complete'])
        self.assertEqual(result['missing'], 1)
        missing = expected('unique_offers', dict(data, expected_total=2, pages=data['pages'][:1]))
        self.assertEqual(missing['missing_pages'], 1)
        self.assertFalse(missing['complete'])
        failed = deepcopy(data)
        failed['pages'][1]['error'] = 'HTTP 503'
        self.assertEqual(expected('unique_offers', failed)['unique'], 2)
        self.assertFalse(expected('unique_offers', dict(data, expected_total=None))['complete'])
        with self.assertRaises(ValueError):
            expected('unique_offers', dict(data, pages=[data['pages'][0], data['pages'][0]]))

    def test_complete_counter_consistency(self):
        data = {'requested': 10, 'checked': 8, 'failed': 2, 'matches': 3}
        self.assertFalse(expected('report_completeness', data)['complete'])
        wrong = {'checked': 8, 'failed': 2, 'matches': 3, 'complete': True}
        self.assertEqual(check_answer('report_completeness', data, wrong)['status'], 'REJECTED')
        self.assertTrue(expected('report_completeness', dict(data, checked=10, failed=0))['complete'])
        with self.assertRaises(ValueError):
            expected('report_completeness', dict(data, matches=9))

    def test_variant_ean_does_not_override_features(self):
        source = {'model': 'Terra', 'color': 'black', 'quantity': 1, 'ean': '001'}
        payload = {'source': source, 'offer': dict(source, color='white')}
        self.assertFalse(expected('variant_match', payload)['match'])
        self.assertIsNone(expected('variant_match', dict(payload, offer=dict(source, color=None)))['match'])
        self.assertIsNone(expected('variant_match', dict(payload, offer=dict(source, ean='002')))['match'])

    def test_evidence_id_quote_and_review_status(self):
        data = {'criterion': 'Dishwasher safe?', 'offers': [{'id': '001', 'description': 'Wash by hand.'}]}
        answer = {'items': [{'id': '001', 'decision': 'no', 'evidence': 'Wash by hand.'}]}
        self.assertEqual(check_answer('description_extract', data, answer)['status'], 'NEEDS_REVIEW')
        # A verbatim quote alone cannot prove that its semantic classification is right.
        ambiguous = {'items': [{'id': '001', 'decision': 'yes', 'evidence': 'Wash by hand.'}]}
        self.assertNotEqual(check_answer('description_extract', data, ambiguous)['status'], 'ACCEPTED')
        for item in ({'id': '999', 'decision': 'no', 'evidence': 'Wash by hand.'},
                     {'id': '001', 'decision': 'yes', 'evidence': 'Dishwasher safe.'}):
            self.assertEqual(check_answer('description_extract', data, {'items': [item]})['status'], 'REJECTED')

    def test_json_normalization_is_lossless_and_not_guessing(self):
        value, changes = parse_proposal('```json\n{"complete":false}\n```')
        self.assertFalse(value['complete'])
        self.assertEqual(changes, ['removed_whole_json_fence'])
        for text in ('Result: {"complete":false}', '{"x":1,"x":2}', '{"x":NaN}', '{} {}'):
            with self.assertRaises(ValueError):
                parse_proposal(text)

    def test_unapproved_knowledge_never_loads(self):
        self.assertIn('purchase_cost', instructions('profit_net'))
        with self.assertRaises(ValueError):
            load_procedure('invented_procedure')
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'draft.json'
            path.write_text(json.dumps({'status': 'draft', 'approved_by': 'model'}))
            with patch('oms.agent.memory.CATALOG', path):
                with self.assertRaises(ValueError):
                    load_procedure('profit_net')

    def test_live_page_does_not_imply_whole_catalog_complete(self):
        async def backend(name, arguments):
            self.assertEqual(name, 'allegro_offers')
            self.assertEqual(arguments['alias'], 'explicit')
            return {'offers': [{'id': '123', 'name': 'Product'}], 'totalCount': 9}
        result = asyncio.run(execute('allegro_list', {'account': 'explicit', 'limit': 1, 'offset': 0}, backend))
        verified = result['verified_result']
        self.assertTrue(verified['scope_complete'])
        self.assertFalse(verified['catalog_complete'])
        self.assertTrue(verified['has_more'])

    def test_scope_blocks_wrong_account_generic_tool_and_expired_context(self):
        directory, scope = make_context('allegro_list', {'account': 'explicit', 'limit': 1, 'offset': 0})
        # Cleanup only files created by this test, never any surrounding task directory.
        self.addCleanup(lambda: [path.unlink(missing_ok=True) for path in directory.iterdir()])
        with self.assertRaises(ValueError):
            check_scope(scope, 'allegro_list', dict(scope['payload'], account='other'))
        with patch.dict(os.environ, {'OMS_AGENT_TASK_FILE': str(directory / 'context.json')}):
            server = build_server(('allegro',), compact=True)
            with self.assertRaisesRegex(Exception, 'only their approved'):
                asyncio.run(server.call_tool('oms_read', {'name': 'allegro_accounts', 'arguments': {}}))
        expired = dict(scope, expires_at=0)
        with self.assertRaisesRegex(ValueError, 'deadline'):
            check_scope(expired, 'allegro_list', scope['payload'])

    def test_wrong_model_answer_is_not_silently_replaced_by_code(self):
        payload = {'basis':'net','currency':'PLN','revenue':'100','purchase_cost':None,'commission':'10','delivery':'5'}
        response = {'choices':[{'message':{'content':'{"profit":"85.00","missing":["purchase_cost"]}'},'finish_reason':'stop'}]}
        with tempfile.TemporaryDirectory() as directory, \
             patch('oms.agent.runner.WORKSPACE',Path(directory)), \
             patch('urllib.request.urlopen',return_value=io.BytesIO(json.dumps(response).encode())):
            result=run_task('profit_net',payload,credential=lambda:'synthetic-test-credential')
            self.assertEqual(result['status'],'REJECTED')
            self.assertEqual(result['proposal']['profit'],'85.00')
            self.assertIsNone(result['verified_result']['profit'])
            self.assertTrue(Path(result['artifact']).is_file())
            review=json.loads(Path(result['review_request']).read_text(encoding='utf-8'))
            self.assertEqual(review['status'],'pending_codex_review')
            self.assertFalse(review['may_activate_knowledge'])

    def test_scoped_mcp_persists_proof_for_approved_calculation(self):
        payload={'requested':10,'checked':8,'failed':2,'matches':3}
        directory,scope=make_context('report_completeness',payload)
        self.addCleanup(lambda:[path.unlink(missing_ok=True) for path in directory.iterdir()])
        with patch.dict(os.environ,{'OMS_AGENT_TASK_FILE':str(directory/'context.json')}):
            server=build_server(('allegro',),compact=True)
            asyncio.run(server.call_tool('oms_read',{'name':'oms_apply_procedure','arguments':{
                'procedure_id':'report_completeness','payload':payload}}))
        proof=json.loads((directory/'trusted-result.json').read_text(encoding='utf-8'))
        self.assertFalse(proof['verified_result']['complete'])
        self.assertEqual(proof['catalog_sha256'],scope['catalog_sha256'])

    def test_cli_defaults_to_verified_mcp_not_raw_model_arithmetic(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'input.json'
            path.write_text('{"requested":0,"checked":0,"failed":0,"matches":0}')
            fake={'status':'ACCEPTED','proposal':{},'verified_result':{},'errors':[],'artifact':'synthetic'}
            with patch('oms.agent.runner.sync_opencode_config'), \
                 patch('oms.agent.runner.run_task',return_value=fake) as run, \
                 contextlib.redirect_stdout(io.StringIO()):
                code=task_main(['--procedure','report_completeness','--input',str(path)],credential=lambda:'test')
            self.assertEqual(code,0)
            self.assertEqual(run.call_args.args[2],'opencode')

    def test_fabricated_empty_catalog_without_tool_proof_is_rejected(self):
        answer={'account':'explicit','offers':[],'returned':0,'total_count':0,
                'has_more':False,'scope_complete':True,'catalog_complete':True}
        class FakeProcess:
            def __init__(self,command,**kwargs):
                kwargs['stdout'].write(json.dumps({'type':'text','part':{'text':json.dumps(answer)}})+'\n')
            def wait(self,timeout): return 0
        with tempfile.TemporaryDirectory() as directory, \
             patch('oms.agent.runner.WORKSPACE',Path(directory)), \
             patch('subprocess.Popen',FakeProcess):
            result=run_task('allegro_list',{'account':'explicit','limit':1,'offset':0},
                            engine='opencode',credential=lambda:'test')
            self.assertEqual(result['status'],'REJECTED')
            self.assertIn('source result missing',' '.join(result['errors']))

    def test_model_api_failure_returns_rejection_and_preserves_verified_math(self):
        payload={'requested':3,'checked':2,'failed':1,'matches':0}
        with tempfile.TemporaryDirectory() as directory, \
             patch('oms.agent.runner.WORKSPACE',Path(directory)), \
             patch('urllib.request.urlopen',side_effect=TimeoutError('synthetic timeout')):
            result=run_task('report_completeness',payload,credential=lambda:'test')
            self.assertEqual(result['status'],'REJECTED')
            self.assertFalse(result['verified_result']['complete'])
            self.assertIn('Model API failed',' '.join(result['errors']))
