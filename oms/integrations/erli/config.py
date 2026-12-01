from oms.config import WORKSPACE, integration_data
import re
from pathlib import Path
from oms.credentials import Vault

ROOT = WORKSPACE
DATA = integration_data('erli')
BASE_URL = 'https://erli.pl/svc/shop-api'


class Accounts:
    def __init__(self):
        self.vault = Vault('OMS-v2-Erli-MCP')

    def get(self, alias):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', alias):
            raise ValueError('Nieprawidłowy alias konta.')
        with self.vault.lock:
            account = self.vault.load().get('accounts', {}).get(alias)
        if not account:
            raise ValueError('Brak połączenia Erli. Zaimportuj plik z ERLI_API_KEY.')
        return account

    def list(self):
        with self.vault.lock:
            accounts = self.vault.load().get('accounts', {})
        return [{'account': alias, 'configured': True, 'shop_id': a.get('shop_id'),
                 'shop_name': a.get('shop_name'), 'markets': a.get('markets'),
                 'scopes': a.get('scopes')} for alias, a in accounts.items()]

    def import_file(self, source, alias='erli'):
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', alias):
            raise ValueError('Nieprawidłowy alias konta.')
        values = {}
        for line in Path(source).read_text(encoding='utf-8-sig').splitlines():
            if line.lstrip().startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip().strip('"').strip("'")
        key = values.get('ERLI_API_KEY') or values.get('ERLI_TOKEN')
        if not key or any(c.isspace() for c in key):
            raise ValueError('Brak poprawnego ERLI_API_KEY lub ERLI_TOKEN.')
        if values.get('ERLI_BASE_URL', BASE_URL).rstrip('/') != BASE_URL:
            raise ValueError('Dozwolony jest wyłącznie oficjalny adres API Erli.')
        with self.vault.lock:
            state = self.vault.load()
            state.setdefault('accounts', {})[alias] = {'api_key': key}
            self.vault.save(state)
        return self.list()

    def remember_shop(self, alias, data):
        with self.vault.lock:
            state = self.vault.load()
            a = state['accounts'][alias]
            a.update(shop_id=data.get('id'), shop_name=data.get('name'),
                     markets=data.get('markets'), scopes=data.get('scopes'))
            self.vault.save(state)
