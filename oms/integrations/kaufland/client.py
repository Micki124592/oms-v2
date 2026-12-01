"""Signed, read-only Kaufland Seller API with explicit account and storefront."""
import hashlib
import hmac
import re
import time

import httpx

from oms.credentials import Vault

BASE_URL = 'https://sellerapi.kaufland.com/v2'
SERVICE = 'OMS-v2-Kaufland-MCP'


def sign(method, uri, body, timestamp, secret):
    return hmac.new(secret.encode(), '\n'.join([method, uri, body, str(timestamp)]).encode(), hashlib.sha256).hexdigest()


def alias(value):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,50}', value):
        raise ValueError('Nieprawidłowy alias Kaufland.')
    return value


class Kaufland:
    def __init__(self, vault=None, transport=None):
        self.vault = vault if vault is not None else Vault(SERVICE)
        self.transport = transport

    def accounts(self) -> dict:
        """List local aliases without exposing credentials."""
        with self.vault.lock:
            entries = self.vault.load().get('accounts', {})
        return {'accounts': [{'alias': name, 'configured': bool(entry.get('client_key') and entry.get('secret_key'))}
                             for name, entry in sorted(entries.items())]}

    def save(self, account, client_key, secret_key):
        alias(account)
        if not re.fullmatch(r'[a-fA-F0-9]{32}', client_key) or not re.fullmatch(r'[a-fA-F0-9]{64}', secret_key):
            raise ValueError('Wymagany Client Key (32 znaki hex) i Secret Key (64 znaki hex).')
        with self.vault.lock:
            state = self.vault.load()
            entries = state.setdefault('accounts', {})
            candidate = {'client_key': client_key, 'secret_key': secret_key}
            if account in entries and entries[account] != candidate:
                raise ValueError('Alias już istnieje z innymi kluczami; nie zastąpiono konfiguracji.')
            entries[account] = candidate
            self.vault.save(state)

    def _request(self, account, path, params=None):
        alias(account)
        with self.vault.lock:
            credentials = self.vault.load().get('accounts', {}).get(account)
        if not credentials:
            raise ValueError('Brak konfiguracji wskazanego konta Kaufland.')
        timestamp = str(int(time.time()))
        request = httpx.Request('GET', BASE_URL + path, params=params)
        request.headers.update({'Accept': 'application/json', 'User-Agent': 'Inhouse_development',
                                'Shop-Client-Key': credentials['client_key'], 'Shop-Timestamp': timestamp,
                                'Shop-Signature': sign('GET', str(request.url), '', timestamp, credentials['secret_key'])})
        try:
            with httpx.Client(timeout=30, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                response = client.send(request)
        except httpx.HTTPError:
            raise RuntimeError('Nie udało się połączyć z Kaufland.') from None
        if not response.is_success:
            raise RuntimeError(f'Kaufland HTTP {response.status_code}.')
        try:
            body = response.json()
        except ValueError:
            raise RuntimeError('Nieprawidłowy JSON Kaufland.') from None
        if not isinstance(body, dict) or 'data' not in body:
            raise RuntimeError('Nieprawidłowa odpowiedź Kaufland.')
        return body

    def storefronts(self, account: str) -> dict:
        """Read storefronts created by this seller, regardless of activation status."""
        return {'account': account, **self._request(account, '/info/storefront')}

    def _page(self, account, storefront, limit, offset):
        if not re.fullmatch(r'[a-z]{2}', storefront):
            raise ValueError('Podaj jawny kod rynku, np. pl lub de.')
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or offset < 0:
            raise ValueError('limit: 1-100; offset: >=0.')
        markets = self.storefronts(account)['data']
        if not isinstance(markets, list) or storefront not in markets:
            raise ValueError('Rynek nie występuje na liście rynków tego konta.')
        return {'storefront': storefront, 'limit': limit, 'offset': offset}

    def units(self, account: str, storefront: str, limit: int = 20, offset: int = 0, id_offer: str | None = None) -> dict:
        """Read one page of seller offers; no automatic pagination."""
        params = self._page(account, storefront, limit, offset)
        if id_offer is not None:
            params['id_offer'] = id_offer
        return {'account': account, 'storefront': storefront, **self._request(account, '/units', params)}

    def order_units(self, account: str, storefront: str, limit: int = 20, offset: int = 0, created_from: str | None = None) -> dict:
        """Read one page of order units, optionally since an ISO timestamp."""
        params = self._page(account, storefront, limit, offset)
        if created_from is not None:
            from datetime import datetime
            if not created_from.endswith('Z'):
                raise ValueError('Data wymaga UTC: YYYY-MM-DDTHH:mm:ssZ.')
            datetime.fromisoformat(created_from.replace('Z', '+00:00'))
            params['ts_created_from_iso'] = created_from
        return {'account': account, 'storefront': storefront, **self._request(account, '/order-units', params)}
