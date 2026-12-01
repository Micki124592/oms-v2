from oms.config import WORKSPACE, integration_data
from pathlib import Path
from urllib.parse import urlsplit

from oms.credentials import Vault

WORKSPACE = WORKSPACE
DATA = integration_data('empik')


def validate_base_url(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'https' or parsed.hostname != 'marketplace.empik.com' or parsed.port not in (None,443)
            or parsed.username or parsed.password or parsed.path.rstrip('/') != '/api' or parsed.query or parsed.fragment):
        raise ValueError('Dozwolony adres Empik: https://marketplace.empik.com/api')
    return 'https://marketplace.empik.com/api'


class Accounts:
    def __init__(self):
        self.vault = Vault('OMS-v2-Empik-MCP')

    def get(self, alias='empik'):
        with self.vault.lock:
            account = self.vault.load().get('accounts', {}).get(alias)
        if not account:
            raise ValueError('Brak konta Empik. Uruchom python -m oms configure empik import-config.')
        validate_base_url(account['base_url'])
        return account

    def list(self):
        with self.vault.lock:
            accounts = self.vault.load().get('accounts', {})
        return [{'alias': alias, 'base_url': a['base_url'], 'shop_id': a['shop_id'], 'configured': bool(a.get('api_key'))}
                for alias,a in accounts.items()]

    def import_existing(self):
        from oms.settings import Settings
        # Load only the workspace's existing configuration, independent of cwd.
        from oms.settings import load_dotenv
        load_dotenv(WORKSPACE / '.env')
        s = Settings.from_env()
        s.require_empik()
        base = validate_base_url(s.empik_api_base_url)
        if not s.empik_shop_id.isdigit():
            raise ValueError('EMPIK_SHOP_ID musi wskazywać jeden konkretny sklep.')
        with self.vault.lock:
            state = self.vault.load()
            state.setdefault('accounts', {})['empik'] = {'base_url': base, 'shop_id': int(s.empik_shop_id), 'api_key': s.empik_api_key}
            self.vault.save(state)
        return self.list()
