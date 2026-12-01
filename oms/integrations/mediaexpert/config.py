from oms.config import WORKSPACE, integration_data
import re
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from oms.credentials import Vault

WORKSPACE = WORKSPACE
DATA = integration_data('mediaexpert')
ORIGIN = 'https://tergpl-prod.mirakl.net'
BASE_URL = ORIGIN + '/api'


def validate_base_url(url):
    p = urlsplit(url)
    if (p.scheme != 'https' or p.hostname != 'tergpl-prod.mirakl.net'
            or p.port not in (None, 443) or p.username or p.password
            or p.path.rstrip('/') != '/api' or p.query or p.fragment):
        raise ValueError('Dozwolony jest wyłącznie oficjalny adres API Media Expert.')
    return BASE_URL


class Accounts:
    def __init__(self):
        self.vault = Vault('OMS-v2-MediaExpert-MCP')

    def get(self, alias='mediaexpert'):
        with self.vault.lock:
            account = self.vault.load().get('accounts', {}).get(alias)
        if not account:
            raise ValueError('Brak podłączonego konta Media Expert.')
        validate_base_url(account['base_url'])
        return account

    def list(self):
        with self.vault.lock:
            accounts = self.vault.load().get('accounts', {})
        return [{'alias': alias, 'base_url': a['base_url'], 'shop_id': a['shop_id'],
                 'shop_name': a.get('shop_name'), 'configured': bool(a.get('api_key'))}
                for alias, a in accounts.items()]

    def connect(self, api_key, alias='mediaexpert', shop_id=None, transport=None):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', alias):
            raise ValueError('Nieprawidłowy alias.')
        if not api_key or any(c.isspace() for c in api_key):
            raise ValueError('Nieprawidłowy klucz API.')
        try:
            with httpx.Client(timeout=45, follow_redirects=False, transport=transport) as client:
                response = client.get(BASE_URL+'/account',
                    headers={'Authorization': api_key, 'Accept': 'application/json'},
                    params={'shop_id': shop_id} if shop_id is not None else {})
        except httpx.RequestError:
            raise RuntimeError('Nie można połączyć się z Media Expert.') from None
        if not response.is_success:
            raise ValueError('Sprawdzenie klucza Media Expert: HTTP '+str(response.status_code))
        data = response.json()
        actual_id = data.get('shop_id')
        if not isinstance(actual_id, int) or isinstance(actual_id, bool):
            raise ValueError('API nie potwierdziło identyfikatora sklepu.')
        if shop_id is not None and str(shop_id) != str(actual_id):
            raise ValueError('API zwróciło inne konto niż wybrane.')
        with self.vault.lock:
            state = self.vault.load()
            state.setdefault('accounts', {})[alias] = {
                'base_url': BASE_URL, 'shop_id': actual_id,
                'shop_name': data.get('shop_name'), 'api_key': api_key}
            self.vault.save(state)
        return self.list()
