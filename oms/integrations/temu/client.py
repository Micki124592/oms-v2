"""Temu EU Open API client for a seller-authorized application."""
import hashlib
import json
import re
import time

import httpx

from oms.credentials import Vault

ENDPOINT = 'https://openapi-b-eu.temu.com/openapi/router'
SERVICE = 'OMS-v2-Temu-MCP'
TOKEN_INFO = 'bg.open.accesstoken.info.get'
SKU_LIST = 'bg.local.goods.sku.list.query'


def sign(fields: dict, secret: str) -> str:
    def encoded(value):
        if isinstance(value, str):
            return value
        return json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True, allow_nan=False)
    message = ''.join(key + encoded(fields[key]) for key in sorted(fields))
    return hashlib.md5((secret + message + secret).encode('utf-8'), usedforsecurity=False).hexdigest().upper()


def alias(value: str) -> str:
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,50}', value):
        raise ValueError('Alias Temu: 1–50 liter, cyfr, myślników lub podkreśleń.')
    return value


class Temu:
    def __init__(self, vault=None, transport=None):
        self.vault = vault if vault is not None else Vault(SERVICE)
        self.transport = transport

    def accounts(self) -> dict:
        """List local shop aliases and credential availability."""
        with self.vault.lock:
            entries = self.vault.load().get('accounts', {})
        return {'accounts': [{'alias': name, 'app_configured': bool(entry.get('app_key') and entry.get('app_secret')),
                              'shop_id': entry.get('shop_id'), 'shop_authorized': bool(entry.get('access_token'))} for name, entry in sorted(entries.items())]}

    def save_app(self, account: str, app_key: str, app_secret: str) -> None:
        account = alias(account)
        if not app_key or not app_secret:
            raise ValueError('Klucz i sekret aplikacji Temu są wymagane.')
        with self.vault.lock:
            state = self.vault.load()
            entry = state.setdefault('accounts', {}).setdefault(account, {})
            if entry.get('app_key') != app_key:
                entry.pop('access_token', None)
                entry.pop('shop_id', None)
            entry.update(app_key=app_key, app_secret=app_secret)
            self.vault.save(state)

    def save_token(self, account: str, shop_id: str, access_token: str, app_account: str | None = None) -> None:
        account = alias(account)
        app_account = alias(app_account or account)
        credentials = self._credentials(app_account)
        if not access_token or not re.fullmatch(r"[0-9]+", shop_id):
            raise ValueError('Wymagany jest access token oraz numeryczny Shop ID.')
        candidate = {key: credentials[key] for key in ('app_key', 'app_secret')}
        candidate.update(access_token=access_token, shop_id=shop_id)
        self._verify_shop(candidate)
        with self.vault.lock:
            state = self.vault.load()
            entries = state.get('accounts', {})
            if entries.get(app_account) != credentials:
                raise RuntimeError('Konfiguracja Temu zmieniła się podczas weryfikacji. Ponów zapis tokenu.')
            existing = entries.get(account, {})
            if existing.get('shop_id') not in (None, shop_id):
                raise ValueError('Alias Temu jest już przypisany do innego Shop ID.')
            entries[account] = candidate
            self.vault.save(state)

    def _verify_shop(self, credentials: dict) -> dict:
        info = self._request(TOKEN_INFO, credentials)
        if not isinstance(info, dict) or str(info.get('mallId')) != credentials.get('shop_id'):
            raise RuntimeError('Temu nie potwierdziło zgodności tokenu ze wskazanym Shop ID.')
        return info

    def _credentials(self, account: str) -> dict:
        account = alias(account)
        with self.vault.lock:
            entry = self.vault.load().get('accounts', {}).get(account)
        if not entry or not entry.get('app_key') or not entry.get('app_secret'):
            raise ValueError('Brak aplikacji Temu dla wskazanego aliasu.')
        return entry

    def _request(self, method: str, credentials: dict, params: dict | None = None):
        token = credentials.get('access_token')
        if not token:
            raise ValueError('Brak tokenu sklepu. Autoryzuj aplikację w Temu Seller Center.')
        fields = {**(params or {}), 'type': method, 'app_key': credentials['app_key'],
                  'access_token': token, 'timestamp': str(int(time.time())), 'data_type': 'JSON'}
        fields['sign'] = sign(fields, credentials['app_secret'])
        try:
            with httpx.Client(timeout=25, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                response = client.post(ENDPOINT, json=fields)
        except httpx.HTTPError:
            raise RuntimeError('Nie udało się połączyć z Temu EU.') from None
        if not response.is_success:
            raise RuntimeError(f'Temu HTTP {response.status_code}.')
        try:
            body = response.json()
        except ValueError:
            raise RuntimeError('Temu zwróciło nieprawidłowy JSON.') from None
        if not isinstance(body, dict) or body.get('success') is not True:
            code = body.get('errorCode') if isinstance(body, dict) else None
            if type(code) is not int:
                code = 'nieznany'
            raise RuntimeError(f'Temu odrzuciło operację. Kod API: {code}.')
        return body.get('result')

    def check(self, account: str) -> dict:
        """Verify shop authorization with Temu EU without exposing token details."""
        credentials = self._credentials(account)
        info = self._verify_shop(credentials)
        scopes = info.get('apiScopeList')
        return {'account': account, 'shop_id': credentials['shop_id'], 'connected': True,
                'sku_scope': SKU_LIST in scopes if isinstance(scopes, list) else None}

    def skus(self, account: str, status_filter: int, page: int = 1, page_size: int = 20) -> dict:
        """Read a page of seller SKUs with the explicit Temu SKU status filter."""
        if type(page) is not int or page < 1 or type(page_size) is not int or not 1 <= page_size <= 25:
            raise ValueError('Wymagana strona >=1 oraz page_size w zakresie 1–25.')
        if type(status_filter) is not int or status_filter < 0:
            raise ValueError('Podaj kod statusu SKU zgodny z dokumentacją Twojej aplikacji Temu.')
        result = self._request(SKU_LIST, self._credentials(account), {
            'skuStatusFilterType': status_filter, 'pageNo': page, 'pageSize': page_size})
        return {'account': account, 'page': page, 'page_size': page_size, 'data': result}
