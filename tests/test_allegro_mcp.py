import threading
import unittest
from copy import deepcopy
from unittest.mock import patch

from oms.integrations.allegro.core import Allegro, ApiError, Vault


class MemoryVault:
    def __init__(self):
        self.lock = threading.RLock()
        self.state = {'app': {'client_id': 'id', 'client_secret': 'secret'}}

    def load(self):
        return deepcopy(self.state)

    def save(self, state):
        self.state = deepcopy(state)


class AllegroTests(unittest.TestCase):
    def test_large_credentials_are_chunked_and_replaced(self):
        class Backend:
            values = {}
            def get_password(self, service, user):
                return self.values.get(service)
            def set_password(self, service, user, value):
                self.assert_size(value)
                self.values[service] = value
            def assert_size(self, value):
                assert len(value.encode('utf-16-le')) <= 2560
            def delete_password(self, service, user):
                del self.values[service]
        vault = Vault.__new__(Vault)
        vault.backend = Backend()
        state = {'token': 'x' * 15000}
        vault.save(state)
        self.assertEqual(vault.load(), state)
        vault.save({'token': 'new'})
        self.assertEqual(vault.load(), {'token': 'new'})
        self.assertEqual(len(vault.backend.values), 2)

    def setUp(self):
        self.vault = MemoryVault()
        self.client = Allegro(self.vault)

    @patch('oms.integrations.allegro.core.request')
    def test_connect_pending_success_and_no_secret_output(self, request):
        request.return_value = {'device_code': 'PRIVATE', 'user_code': 'PUBLIC', 'verification_uri': 'https://allegro.pl', 'expires_in': 600, 'interval': 5}
        result = self.client.begin('onoplus_pl')
        self.assertNotIn('device_code', result)
        self.assertEqual(self.client.finish('onoplus_pl')['status'], 'pending')
        self.assertEqual(request.call_count, 1)
        self.vault.state['accounts']['onoplus_pl']['pending']['next_poll'] = 0
        request.return_value = {'access_token': 'ACCESS', 'refresh_token': 'REFRESH', 'expires_in': 1000}
        self.assertEqual(self.client.finish('onoplus_pl')['status'], 'connected')
        self.assertNotIn('ACCESS', str(self.client.accounts()))
        self.assertNotIn('pending', self.vault.state['accounts']['onoplus_pl'])

    @patch('oms.integrations.allegro.core.request')
    def test_reconnect_preserves_old_token_until_matching_login(self, request):
        self.vault.state['accounts'] = {'one': {'token': {'access_token': 'old'}}}
        request.return_value = {'device_code': 'private', 'expires_in': 600, 'interval': 5}
        self.client.begin('one', reconnect=True)
        self.assertEqual(self.vault.state['accounts']['one']['token']['access_token'], 'old')
        self.assertEqual(self.client.finish('one')['status'], 'pending')
        self.vault.state['accounts']['one']['pending']['next_poll'] = 0
        request.side_effect = [{'access_token': 'new', 'refresh_token': 'new_refresh', 'expires_in': 1000}, {'id': '123', 'login': 'ONE'}]
        self.assertEqual(self.client.finish('one')['status'], 'connected')
        self.assertEqual(self.vault.state['accounts']['one']['token']['access_token'], 'new')
        self.assertEqual(self.vault.state['accounts']['one']['profile']['login'], 'ONE')

    @patch('oms.integrations.allegro.core.request')
    def test_reconnect_routes_known_user_id_to_correct_account(self, request):
        import base64,json
        def issued(uid):
            return 'header.' + base64.urlsafe_b64encode(json.dumps({'user_name': uid}).encode()).decode().rstrip('=') + '.signature'
        self.vault.state['accounts'] = {
            'one': {'token': {'access_token': issued('111')}, 'pending': {
                'device_code': 'private', 'expires_at': 9999999999, 'next_poll': 0, 'expected_login': 'one'}},
            'two': {'token': {'access_token': issued('222')}}}
        request.return_value = {'access_token': issued('222'), 'refresh_token': 'new_refresh', 'expires_in': 1000}
        self.assertEqual(self.client.finish('one')['alias'], 'two')
        self.assertEqual(self.vault.state['accounts']['two']['token']['refresh_token'], 'new_refresh')
        self.assertEqual(self.vault.state['accounts']['one']['token']['access_token'], issued('111'))
        self.assertEqual(request.call_count, 1)

    @patch('oms.integrations.allegro.core.request')
    def test_reconnect_matches_user_without_profile_scope(self, request):
        import base64,json
        token = 'header.' + base64.urlsafe_b64encode(json.dumps({'user_name': '111'}).encode()).decode().rstrip('=') + '.signature'
        self.vault.state['accounts'] = {'one': {'token': {'access_token': token}, 'pending': {
            'device_code': 'private', 'expires_at': 9999999999, 'next_poll': 0, 'expected_login': 'one'}}}
        request.side_effect = [{'access_token': token, 'refresh_token': 'new_refresh', 'expires_in': 1000}, ApiError(403, 'request_failed')]
        self.assertEqual(self.client.finish('one')['status'], 'connected')
        self.assertEqual(self.vault.state['accounts']['one']['token']['refresh_token'], 'new_refresh')

    @patch('oms.integrations.allegro.core.request')
    def test_reconnect_wrong_login_preserves_connection(self, request):
        self.vault.state['accounts'] = {'one': {'token': {'access_token': 'old'}, 'pending': {
            'device_code': 'private', 'expires_at': 9999999999, 'next_poll': 0, 'expected_login': 'one'}}}
        request.side_effect = [{'access_token': 'new', 'expires_in': 1000}, {'id': '999', 'login': 'two'}]
        result = self.client.finish('one')
        self.assertEqual(result['status'], 'wrong_account')
        self.assertEqual(self.vault.state['accounts']['one']['token']['access_token'], 'old')
        self.assertNotIn('pending', self.vault.state['accounts']['one'])

    @patch('oms.integrations.allegro.core.request')
    def test_refresh_rotates_only_selected_account(self, request):
        old = {'access_token': 'old', 'refresh_token': 'refresh', 'expires_at': 0}
        self.vault.state['accounts'] = {'one': {'token': old.copy()}, 'two': {'token': old.copy()}}
        request.side_effect = [{'access_token': 'new', 'refresh_token': 'rotated', 'expires_in': 1000}, {'offers': []}]
        self.client.offers('one')
        self.assertEqual(self.vault.state['accounts']['one']['token']['refresh_token'], 'rotated')
        self.assertEqual(self.vault.state['accounts']['two']['token']['refresh_token'], 'refresh')
        self.assertEqual(request.call_args.args[1]['Authorization'], 'Bearer new')

    @patch('oms.integrations.allegro.core.request')
    def test_slow_down_and_denied(self, request):
        self.vault.state['accounts'] = {'one': {'pending': {'device_code': 'private', 'next_poll': 0, 'expires_at': 9999999999, 'interval': 5}}}
        request.side_effect = ApiError(400, 'slow_down')
        self.assertEqual(self.client.finish('one')['retry_after'], 10)
        self.vault.state['accounts']['one']['pending']['next_poll'] = 0
        request.side_effect = ApiError(400, 'access_denied')
        with self.assertRaises(ApiError):
            self.client.finish('one')
        self.assertNotIn('pending', self.vault.state['accounts']['one'])

    def test_rejects_path_injection_and_invalid_pagination(self):
        with self.assertRaises(ValueError):
            self.client.offer('one', '../me')
        with self.assertRaises(ValueError):
            self.client.offers('one', limit=101)
        with self.assertRaises(ValueError):
            self.client.begin('../two')
