import base64
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from chatwoot.outbound import Sender, LocalReject, Rejected, Uncertain, validate_job
from chatwoot.outbound_worker import process, recover_receipts


MAPPING = {('allegro', 'onoplus_pl'): 1, ('empik', 'empik'): 4,
           ('mediaexpert', 'mediaexpert'): 10, ('aliexpress', 'aliexpress'): 5,
           ('emag', 'ro'): 6, ('erli', 'erli'): 9, ('vonhalsky', 'vonhalsky'): 11}


def job(source='allegro', account='onoplus_pl'):
    return {'id': 123, 'claim_token': 'a' * 32, 'content': 'Dziękujemy za wiadomość.',
            'source': source, 'source_account': account, 'thread_id': 'thread-1',
            'thread_key': f'oms:{source}:{account}:thread-1', 'inbox_id': MAPPING[(source, account)],
            'private': False, 'imported': False, 'sender_type': 'User', 'attachments': []}


class FakeLock:
    def __enter__(self): return self
    def __exit__(self, *args): pass


class FakeAllegro:
    vault = None

    def __init__(self): self.vault = self
    lock = FakeLock()
    def get(self, *args, **kwargs): return {'id': 'thread-1', 'status': 'OPEN'}
    def load(self): return {'accounts': {'onoplus_pl': {'token': {'access_token': 'SECRET_TOKEN'}}}}


class FakeMirakl:
    api_origin = 'https://marketplace.empik.com'

    def __init__(self, participants=None):
        self.accounts = self
        self.participants = participants if participants is not None else [
            {'type': 'SHOP', 'id': '42'}, {'type': 'CUSTOMER', 'id': 'buyer-1'}, {'type': 'OPERATOR'}]

    def get(self, alias): return {'api_key': 'SECRET_KEY', 'shop_id': 42, 'base_url': self.api_origin + '/api'}
    def validate_base_url(self, url): pass
    def read(self, *args, **kwargs):
        return {'success': True, 'data': {'id': 'thread-1', 'current_participants': self.participants}}


class OutboundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_root = Path(__file__).resolve().parents[1] / 'data' / 'test-temp'
        cls.temp_root.mkdir(parents=True, exist_ok=True)

    def sender(self, handler, **kwargs):
        return Sender(MAPPING, transport=httpx.MockTransport(handler), allegro=FakeAllegro(), **kwargs)

    def test_private_imported_bot_and_wrong_inbox_never_send(self):
        variants = [{'private': True}, {'imported': True}, {'sender_type': 'AgentBot'},
                    {'inbox_id': 2}, {'thread_key': 'oms:allegro:dana24online:thread-1'}, {'thread_id': '../profile'}]
        for change in variants:
            with self.subTest(change=change), self.assertRaises(LocalReject):
                validate_job({**job(), **change}, MAPPING)

    def test_all_readonly_channels_block_plain_replies(self):
        for source, account in [('aliexpress', 'aliexpress'), ('emag', 'ro'), ('erli', 'erli'), ('vonhalsky', 'vonhalsky')]:
            with self.subTest(source=source), self.assertRaises(LocalReject):
                validate_job(job(source, account), MAPPING)

    def test_length_validation_before_any_network_write(self):
        for text in ['', 'x' * 2001]:
            with self.assertRaises(LocalReject): validate_job({**job(), 'content': text}, MAPPING)
        with self.assertRaises(LocalReject): validate_job({**job('empik', 'empik'), 'content': 'ok'}, MAPPING)

    def test_allegro_text_preserved_and_return_id_verified(self):
        sent = []
        def handle(request):
            sent.append(request)
            return httpx.Response(201, json={'id': 'remote-1', 'thread': {'id': 'thread-1'}, 'status': 'VERIFYING'})
        sender = self.sender(handle)
        result = sender.send(sender.prepare(job()))
        self.assertEqual(result['remote_id'], 'remote-1')
        self.assertEqual(json.loads(sent[0].content)['text'], job()['content'])
        self.assertEqual(sent[0].headers['Authorization'], 'Bearer SECRET_TOKEN')
        self.assertEqual(len(sent), 1)

    def test_wrong_thread_success_is_uncertain(self):
        sender = self.sender(lambda r: httpx.Response(201, json={'id': 'remote-1', 'thread': {'id': 'wrong'}}))
        with self.assertRaises(Uncertain): sender.send(sender.prepare(job()))

    def test_timeout_has_no_retry(self):
        calls = []
        def fail(request):
            calls.append(request)
            raise httpx.ReadTimeout('timeout', request=request)
        sender = self.sender(fail)
        with self.assertRaises(Uncertain): sender.send(sender.prepare(job()))
        self.assertEqual(len(calls), 1)

    def test_http_500_redirect_and_invalid_success_json_are_uncertain(self):
        for response in [httpx.Response(500), httpx.Response(302, headers={'Location': 'https://other.test'}),
                         httpx.Response(201, content='not JSON'), httpx.Response(200, json={'id': '../bad', 'thread': {'id': 'thread-1'}})]:
            calls = []
            def handle(r): calls.append(r); return response
            sender = self.sender(handle)
            with self.assertRaises(Uncertain): sender.send(sender.prepare(job()))
            self.assertEqual(len(calls), 1)

    def test_http_403_rejected(self):
        sender = self.sender(lambda r: httpx.Response(403, json={'secret': 'do not echo'}))
        with self.assertRaises(Rejected) as caught: sender.send(sender.prepare(job()))
        self.assertNotIn('secret', str(caught.exception))

    def test_allegro_attachment_declaration_uses_filename_not_fileName(self):
        raw = b'fake-pdf'
        data = job()
        data['attachments'] = [{'name': 'test.pdf', 'data': base64.b64encode(raw).decode(),
                                'sha256': hashlib.sha256(raw).hexdigest(), 'mime': 'application/pdf'}]
        sent = []
        def handle(request):
            sent.append(request)
            if request.url.path.endswith('/message-attachments'): return httpx.Response(201, json={'id': 'att-1'})
            if request.method == 'PUT': return httpx.Response(200, json={'id': 'att-1'})
            return httpx.Response(201, json={'id': 'remote-1', 'thread': {'id': 'thread-1'}})
        sender = self.sender(handle)
        sender.send(sender.prepare(data))
        self.assertEqual(json.loads(sent[0].content), {'filename': 'test.pdf', 'size': len(raw)})
        self.assertEqual(sent[1].content, raw)
        self.assertEqual(json.loads(sent[2].content)['attachments'], [{'id': 'att-1'}])

    def test_attachment_hash_and_filename_validation(self):
        for name, digest in [('x.pdf', 'wrong'), ('../x.pdf', hashlib.sha256(b'x').hexdigest())]:
            data = job()
            data['attachments'] = [{'name': name, 'data': 'eA==', 'sha256': digest, 'mime': 'application/pdf'}]
            with self.assertRaises(LocalReject): validate_job(data, MAPPING)

    def test_mirakl_sends_only_to_customer_not_authorized_operator(self):
        sent = []
        def handle(request):
            sent.append(request)
            return httpx.Response(201, json={'message_id': 'mirakl-1', 'thread_id': 'thread-1'})
        sender = self.sender(handle, empik=FakeMirakl())
        prepared = sender.prepare(job('empik', 'empik'))
        self.assertEqual(prepared.body['to'], [{'type': 'CUSTOMER', 'id': 'buyer-1'}])
        result = sender.send(prepared)
        self.assertEqual(result['remote_id'], 'mirakl-1')
        self.assertIn(b'name="message_input"', sent[0].content)
        self.assertEqual(sent[0].url.params['shop_id'], '42')

    def test_mediaexpert_uses_its_own_origin_and_key(self):
        gateway = FakeMirakl()
        gateway.api_origin = 'https://tergpl-prod.mirakl.net'
        sender = self.sender(lambda r: httpx.Response(201, json={'message_id': 'm-1', 'thread_id': 'thread-1'}), mediaexpert=gateway)
        prepared = sender.prepare(job('mediaexpert', 'mediaexpert'))
        self.assertEqual(prepared.origin, 'https://tergpl-prod.mirakl.net')

    def test_mirakl_ambiguous_or_wrong_shop_blocks(self):
        for participants in [[{'type': 'SHOP', 'id': 'wrong'}, {'type': 'CUSTOMER', 'id': 'buyer'}],
                             [{'type': 'SHOP', 'id': '42'}, {'type': 'CUSTOMER', 'id': 'a'}, {'type': 'CUSTOMER', 'id': 'b'}]]:
            sender = self.sender(lambda r: None, empik=FakeMirakl(participants))
            with self.assertRaises(LocalReject): sender.prepare(job('empik', 'empik'))

    def test_mirakl_operator_thread_and_html_escaping(self):
        sender = self.sender(lambda r: None, empik=FakeMirakl([{'type': 'SHOP', 'id': '42'}, {'type': 'OPERATOR'}]))
        prepared = sender.prepare({**job('empik', 'empik'), 'content': '<script>hello</script>\nnext'})
        self.assertEqual(prepared.body['to'], [{'type': 'OPERATOR'}])
        self.assertNotIn('<script>', prepared.body['body'])
        self.assertIn('<br>', prepared.body['body'])

    def test_receipt_written_before_ack_and_never_resends_after_ack_failure(self):
        class FakeSender:
            sent = 0
            def prepare(self, item): return item
            def send(self, item): self.sent += 1; return {'remote_id': 'sent-1'}
        sender = FakeSender()
        with tempfile.TemporaryDirectory(dir=self.temp_root) as folder:
            path = Path(folder) / 'receipts'
            def call(action, **kwargs):
                if action == 'attempt': return {'allowed': True}
                self.assertTrue(list(path.glob('*.json')))
                raise RuntimeError('ACK lost')
            with self.assertRaises(RuntimeError): process(job(), sender, call, path)
            saved = json.loads(next(path.glob('*.json')).read_text())
            self.assertEqual(saved['outcome'], 'accepted')
            self.assertEqual(saved['remote_id'], 'sent-1')
            self.assertEqual(sender.sent, 1)
            settled = []
            with patch('chatwoot.outbound_worker.DATA', Path(folder)):
                recover_receipts(lambda action, **kwargs: settled.append((action, kwargs)))
            self.assertEqual(sender.sent, 1)
            self.assertEqual(settled[0][0], 'settle')
            self.assertEqual(settled[0][1]['remote_id'], 'sent-1')
            self.assertTrue(list(path.glob('*.done.json')))

    def test_uncertain_is_settled_without_second_send(self):
        class FakeSender:
            sent = 0
            def prepare(self, item): return item
            def send(self, item): self.sent += 1; raise Uncertain('timeout')
        calls = []
        def call(action, **kwargs): calls.append((action, kwargs)); return {'allowed': True}
        with tempfile.TemporaryDirectory(dir=self.temp_root) as folder:
            sender = FakeSender()
            self.assertEqual(process(job(), sender, call, Path(folder)), 'uncertain')
            self.assertEqual(sender.sent, 1)
            self.assertEqual(calls[-1][1]['outcome'], 'uncertain')

    def test_rejected_preflight_does_not_attempt_write(self):
        class FakeSender:
            def prepare(self, item): raise LocalReject('bad recipient')
            def send(self, item): raise AssertionError('must not send')
        calls = []
        def call(action, **kwargs): calls.append(action); return {}
        with tempfile.TemporaryDirectory(dir=self.temp_root) as folder:
            self.assertEqual(process(job(), FakeSender(), call, Path(folder)), 'failed')
            self.assertEqual(calls, ['settle'])


if __name__ == '__main__': unittest.main()
