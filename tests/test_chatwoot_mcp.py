import unittest

import httpx

from oms.integrations.chatwoot.client import Chatwoot, positive_id, validate_url


class FakeLock:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


class FakeVault:
    lock = FakeLock()

    def load(self):
        return {'base_url': 'http://localhost:3001', 'account_id': 1, 'api_token': 'PRIVATE_TEST_TOKEN'}


class ChatwootTests(unittest.TestCase):
    def setUp(self):
        self.sent = []

        def respond(request):
            self.sent.append(request)
            return httpx.Response(200, json={'accounts': [{'id': 1}], 'email': 'admin@example.test',
                                           'access_token': 'PRIVATE_TEST_TOKEN'})

        self.client = Chatwoot(FakeVault(), httpx.MockTransport(respond))

    def test_credentials_are_sent_only_as_header_and_redacted(self):
        result = self.client.inboxes()
        self.assertEqual(self.sent[0].headers['api_access_token'], 'PRIVATE_TEST_TOKEN')
        self.assertNotIn('PRIVATE_TEST_TOKEN', str(result))
        self.assertNotIn('access_token', result)
        self.assertEqual(self.sent[0].url.path, '/api/v1/accounts/1/inboxes')

    def test_connection_verifies_membership(self):
        self.assertTrue(self.client.connection()['connected'])
        self.client.transport = httpx.MockTransport(lambda r: httpx.Response(200, json={'accounts': []}))
        with self.assertRaises(RuntimeError):
            self.client.connection()

    def test_reply_info_distinguishes_chat_from_disputes(self):
        for source, active in [('allegro', True), ('empik', True), ('mediaexpert', True),
                               ('aliexpress', False), ('emag', False), ('erli', False), ('vonhalsky', False)]:
            with self.subTest(source=source):
                self.client.transport = httpx.MockTransport(lambda r: httpx.Response(200, json={
                    'additional_attributes': {'oms_source': source, 'oms_sync_direction': 'bidirectional'}}))
                result = self.client.reply_info(123)
                self.assertEqual(result['public_replies_enabled'], active)
                self.assertFalse(result['financial_actions_from_plain_text'])

    def test_redirect_does_not_forward_token(self):
        sent = []

        def redirect(request):
            sent.append(request)
            return httpx.Response(302, headers={'Location': 'https://example.test'})

        self.client.transport = httpx.MockTransport(redirect)
        with self.assertRaisesRegex(RuntimeError, 'HTTP 302'):
            self.client.inboxes()
        self.assertEqual(len(sent), 1)

    def test_invalid_ids_and_urls_never_send(self):
        for value in ('../profile', 0, -1, True, '1?x=2'):
            with self.assertRaises(ValueError):
                positive_id(value)
        for url in ('http://localhost:3001@evil.test', 'http://evil.test:3001',
                    'http://localhost:3001/api', 'http://localhost:3001?x=2'):
            with self.assertRaises(ValueError):
                validate_url(url)
        with self.assertRaises(ValueError):
            self.client.messages('../profile')
        self.assertEqual(self.sent, [])

    def test_pagination_and_query_encoding(self):
        self.client.contacts('a&b@example.test', 2)
        self.assertEqual(self.sent[-1].url.params['q'], 'a&b@example.test')
        self.client.messages(3, before=42)
        self.assertEqual(self.sent[-1].url.path, '/api/v1/accounts/1/conversations/3/messages')
        self.assertEqual(self.sent[-1].url.params['before'], '42')


if __name__ == '__main__':
    unittest.main()
