from oms.config import WORKSPACE
import re
from pathlib import Path
import httpx
from filelock import FileLock
from oms.credentials import Vault
from oms.settings import Settings

ROOT = WORKSPACE
HOST = 'https://ono-plus.sellasist.pl/api/v1'
PATHS = re.compile(r'/(?:products(?:/\d+)?|products_bulk|products_variants(?:/\d+)?|products_offers|sets_bulk|sets/\d+|orders(?:/\d+)?|ordersshipments(?:/\d+)?|statuses|shipments(?:/\d+)?|categories|manufacturers|warehouses)')


class Gateway:
    def __init__(self):
        self.vault = Vault('OMS-v2-Sellasist-ono-plus')

    @staticmethod
    def request(base, key, path, params=None):
        if not PATHS.fullmatch(path):
            raise ValueError('Nieobsługiwana ścieżka odczytu Sellasist.')
        try:
            with httpx.Client(timeout=60, follow_redirects=False) as client:
                response = client.get(base + path, params=params, headers={'apiKey': key, 'Accept': 'application/json'})
                if response.status_code == 404:
                    return {'http_status':404, 'data':[], 'note':'Brak wyników lub brak wskazanego zasobu.'}
                if response.status_code != 200:
                    raise RuntimeError(f'Sellasist HTTP {response.status_code}; nie zmieniono danych.')
                result = response.json()
        except httpx.HTTPError:
            raise RuntimeError('Nie udało się odczytać Sellasist. Sprawdź połączenie i dostępność panelu.') from None
        return {'http_status':200, 'data':result}

    def connect(self, key):
        checked = self.request(HOST, key, '/products', {'limit':1})
        if checked['http_status'] != 200:
            raise ValueError('Nie potwierdzono połączenia; nie zastąpiono zapisanych danych.')
        with self.vault.lock:
            self.vault.save({'alias':'ono_plus', 'base_url':HOST, 'api_key':key})
        return {'account':'ono_plus','host':'ono-plus.sellasist.pl','connected':True}

    def credentials(self, account):
        if account == 'onoplus':
            settings = Settings.from_env()
            settings.require_sellasist()
            # Keep the existing panel unchanged, and do not permit redirecting its credential.
            if settings.sellasist_api_base_url.rstrip('/') != 'https://onoplus.sellasist.pl/api/v1':
                raise ValueError('Adres dotychczasowego panelu jest inny niż oczekiwano.')
            return settings.sellasist_api_base_url, settings.sellasist_api_key
        if account != 'ono_plus':
            raise ValueError('Wybierz jawnie onoplus lub ono_plus.')
        with self.vault.lock:
            state = self.vault.load()
        if state.get('base_url') != HOST or state.get('alias') != account:
            raise ValueError('Brak osobnego połączenia ono_plus.')
        return HOST, state['api_key']

    def accounts(self):
        with self.vault.lock:
            state = self.vault.load()
        return {'accounts':[{'alias':'onoplus','host':'onoplus.sellasist.pl','configured':bool(Settings.from_env().sellasist_api_key)},
                            {'alias':'ono_plus','host':'ono-plus.sellasist.pl','configured':bool(state.get('api_key'))}],
                'note':'ID produktów, zamówień i zestawów są lokalne dla panelu; nie przenoś powiązań między panelami.'}

    def read(self, account, path, params=None):
        base, key = self.credentials(account)
        return {'account':account, 'host':base.split('/')[2], **self.request(base,key,path,params)}
