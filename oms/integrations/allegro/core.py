from oms.config import WORKSPACE
import base64
import json
import re
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler

SERVICE = 'OMS-v2-Allegro-MCP'
AUTH = 'https://allegro.pl/auth/oauth'
API = 'https://api.allegro.pl'


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ApiError(RuntimeError):
    def __init__(self, status, code):
        self.status, self.code = status, code
        super().__init__(f'Allegro HTTP {status}: {code}')


def request(url, headers, form=None):
    data = urlencode(form).encode() if form is not None else None
    if form is not None:
        headers = {**headers, 'Content-Type': 'application/x-www-form-urlencoded'}
    try:
        with build_opener(NoRedirect()).open(Request(url, data=data, headers=headers), timeout=30) as response:
            return json.load(response)
    except HTTPError as exc:
        try:
            code = json.load(exc).get('error', 'request_failed')
        except (ValueError, AttributeError):
            code = 'request_failed'
        # Never expose response bodies, headers or credentials to an MCP client.
        if code not in {'authorization_pending', 'slow_down', 'access_denied', 'expired_token', 'invalid_grant', 'invalid_client'}:
            code = 'request_failed'
        raise ApiError(exc.code, code) from None
    except URLError:
        raise RuntimeError('Nie można połączyć się z Allegro.') from None


from oms.credentials import Vault


class Allegro:
    def __init__(self, vault):
        self.vault = vault

    @staticmethod
    def alias(value):
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,50}', value):
            raise ValueError('Nazwa konta: 1–50 liter, cyfr, znaków _ lub -.')
        return value

    def oauth(self, state, endpoint, form):
        app = state.get('app')
        if not app:
            raise ValueError('Najpierw uruchom konfigurację aplikacji: python -m oms configure allegro setup')
        basic = base64.b64encode(f"{app['client_id']}:{app['client_secret']}".encode()).decode()
        return request(AUTH + endpoint, {'Authorization': 'Basic ' + basic}, form)

    def accounts(self):
        with self.vault.lock:
            state = self.vault.load()
            return {'configured': bool(state.get('app')), 'accounts': [
                {'alias': alias, 'connected': 'token' in value}
                for alias, value in state.get('accounts', {}).items()]}

    def begin(self, alias, reconnect: bool = False):
        self.alias(alias)
        with self.vault.lock:
            state = self.vault.load()
            account = state.setdefault('accounts', {}).setdefault(alias, {})
            if 'token' in account and not reconnect:
                raise ValueError('Ta nazwa jest już połączona. Użyj nowej nazwy konta.')
            result = self.oauth(state, '/device', {'client_id': state.get('app', {}).get('client_id', '')})
            account['pending'] = {**result, 'expires_at': time.time() + result['expires_in'],
                                  'next_poll': time.time() + result.get('interval', 5)}
            if reconnect:
                account['pending']['expected_login'] = alias
            self.vault.save(state)
            return {key: result[key] for key in ('user_code', 'verification_uri', 'verification_uri_complete', 'expires_in', 'interval') if key in result}

    @staticmethod
    def token(result):
        return {**result, 'expires_at': time.time() + result['expires_in']}

    @staticmethod
    def issued_user_id(token):
        # Used only for tokens obtained directly from Allegro over verified TLS,
        # never as validation of a token supplied by an external MCP caller.
        try:
            part = token.split('.')[1]
            payload = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))
            value = payload.get('user_name')
            return value if isinstance(value, str) and value.isdigit() else None
        except (ValueError, IndexError, AttributeError):
            return None

    def finish(self, alias):
        self.alias(alias)
        with self.vault.lock:
            state = self.vault.load()
            account = state.get('accounts', {}).get(alias, {})
            if 'token' in account and not account.get('pending'):
                return {'status': 'connected', 'alias': alias}
            pending = account.get('pending')
            if not pending:
                raise ValueError('Najpierw rozpocznij podłączanie tego konta.')
            now = time.time()
            if now >= pending['expires_at']:
                del account['pending']
                self.vault.save(state)
                return {'status': 'expired'}
            if now < pending['next_poll']:
                return {'status': 'pending', 'retry_after': max(1, int(pending['next_poll'] - now) + 1)}
            try:
                result = self.oauth(state, '/token', {'grant_type': 'urn:ietf:params:oauth:grant-type:device_code', 'device_code': pending['device_code']})
            except ApiError as exc:
                if exc.code in {'authorization_pending', 'slow_down'}:
                    pending['interval'] = pending.get('interval', 5) + (5 if exc.code == 'slow_down' else 0)
                    pending['next_poll'] = time.time() + pending['interval']
                    self.vault.save(state)
                    return {'status': 'pending', 'retry_after': pending['interval']}
                if exc.code in {'access_denied', 'expired_token'}:
                    del account['pending']
                    self.vault.save(state)
                raise
            if pending.get('expected_login'):
                old_id = self.issued_user_id((account.get('token') or {}).get('access_token', ''))
                new_id = self.issued_user_id(result['access_token'])
                if old_id and new_id and old_id != new_id:
                    # A browser can be logged into another already connected account.
                    # Route a renewed grant by its Allegro user ID, never by label.
                    for actual_alias, actual_account in state.get('accounts', {}).items():
                        actual_id = self.issued_user_id((actual_account.get('token') or {}).get('access_token', ''))
                        if actual_id == new_id:
                            actual_account['token'] = self.token(result)
                            del account['pending']
                            self.vault.save(state)
                            return {'status': 'connected', 'alias': actual_alias, 'requested_alias': alias,
                                    'scope': result.get('scope', ''), 'identity_verified': True}
                    del account['pending']
                    self.vault.save(state)
                    return {'status': 'wrong_account', 'expected': alias, 'actual': new_id,
                            'message': 'Zachowano poprzednie połączenie.'}
                profile = None
                try:
                    profile = request(API + '/me', {'Authorization': 'Bearer ' + result['access_token'],
                                                   'Accept': 'application/vnd.allegro.public.v1+json'})
                except ApiError as exc:
                    if exc.status != 403 or not (old_id and old_id == new_id):
                        raise
                matches = old_id == new_id if old_id and new_id else bool(profile and profile.get('login', '').casefold() == pending['expected_login'].casefold())
                if not matches:
                    del account['pending']
                    self.vault.save(state)
                    return {'status': 'wrong_account', 'expected': alias, 'actual': (profile or {}).get('login', new_id),
                            'message': 'Zachowano poprzednie połączenie. Zaloguj właściwe konto i ponów autoryzację.'}
                if profile:
                    account['profile'] = {'id': profile['id'], 'login': profile['login']}
            account['token'] = self.token(result)
            del account['pending']
            self.vault.save(state)
            return {'status': 'connected', 'alias': alias, 'scope': result.get('scope', '')}

    def get(self, alias, path, params=None, accept='application/vnd.allegro.public.v1+json'):
        self.alias(alias)
        with self.vault.lock:
            state = self.vault.load()
            account = state.get('accounts', {}).get(alias, {})
            token = account.get('token')
            if not token:
                raise ValueError('Konto nie jest połączone.')
            if token['expires_at'] <= time.time() + 60:
                result = self.oauth(state, '/token', {'grant_type': 'refresh_token', 'refresh_token': token['refresh_token']})
                token = account['token'] = self.token(result)
                self.vault.save(state)
            # Keep refresh and request serialized across server processes.
            return request(API + path + ('?' + urlencode(params) if params else ''),
                           {'Authorization': 'Bearer ' + token['access_token'], 'Accept': accept})

    def offers(self, alias: str, limit: int = 20, offset: int = 0, name: str = ''):
        if not 1 <= limit <= 100 or not 0 <= offset <= 9999999:
            raise ValueError('Limit 1–100, offset 0–9999999.')
        params = {'limit': limit, 'offset': offset}
        if name:
            params['name'] = name
        return self.get(alias, '/sale/offers', params)

    def offer(self, alias, offer_id):
        if not re.fullmatch(r'\d{1,30}', offer_id):
            raise ValueError('Numer oferty musi zawierać cyfry.')
        return self.get(alias, '/sale/product-offers/' + offer_id)
