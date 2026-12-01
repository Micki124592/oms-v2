from oms.config import WORKSPACE, integration_data
import time
import uuid
from pathlib import Path

import httpx
from oms.credentials import Vault

ROOT = WORKSPACE
DATA = integration_data('vonhalsky')
ORIGIN = 'https://api.inpost-group.com'
BASE_URL = ORIGIN+'/inpsa'
TOKEN_URL = 'https://account.inpost-group.com/oauth2/token'
SCOPES = 'openid api:categories:read api:offers:read api:offers:write api:orders:read api:orders:write'


def validate_base_url(url):
    if url != BASE_URL:
        raise ValueError('Dozwolone jest wyłącznie produkcyjne API InPost von Halsky.')
    return BASE_URL


class Accounts:
    def __init__(self, transport=None):
        self.vault = Vault('OMS-v2-VonHalsky-MCP')
        self.transport = transport

    def raw(self, alias):
        with self.vault.lock:
            a = self.vault.load().get('accounts', {}).get(alias)
        if not a:
            raise ValueError('Brak skonfigurowanego konta von Halsky.')
        if a.get('environment') != 'prod':
            raise ValueError('To połączenie obsługuje środowisko produkcyjne.')
        return a

    def get(self, alias='vonhalsky'):
        # Reading local configuration never requests a token. Preparing plans is local.
        a = self.raw(alias)
        return {**a, 'base_url':BASE_URL, 'shop_id':a.get('organization_id'),
                'api_key':'Bearer '+a.get('access_token','')}

    def list(self):
        with self.vault.lock:
            accounts = self.vault.load().get('accounts', {})
        return [{'alias':alias, 'environment':a.get('environment'),
                 'organization_id':a.get('organization_id'), 'scope':a.get('scope'),
                 'configured':bool(a.get('client_id') and a.get('client_secret')),
                 'token_valid':a.get('expires_at',0)>time.time()+30}
                for alias,a in accounts.items()]

    def ensure_token(self, alias='vonhalsky', force=False):
        with self.vault.lock:
            state = self.vault.load()
            a = state.get('accounts', {}).get(alias)
            if not a or a.get('environment') != 'prod':
                raise ValueError('Brak produkcyjnego konta von Halsky.')
            if not force and a.get('access_token') and a.get('expires_at',0)>time.time()+30:
                return
            try:
                with httpx.Client(timeout=40, follow_redirects=False, transport=self.transport) as client:
                    r = client.post(TOKEN_URL, data={'grant_type':'client_credentials',
                        'client_id':a['client_id'], 'client_secret':a['client_secret'],
                        'scope':a.get('requested_scope',SCOPES)})
            except httpx.RequestError:
                raise RuntimeError('Nie można odświeżyć tokenu von Halsky.') from None
            if not r.is_success:
                raise RuntimeError('Autoryzacja von Halsky: HTTP '+str(r.status_code))
            d = r.json()
            if not isinstance(d.get('access_token'), str) or d.get('token_type','').lower()!='bearer':
                raise RuntimeError('Nieprawidłowa odpowiedź serwera autoryzacji.')
            a.update(access_token=d['access_token'], expires_at=time.time()+float(d.get('expires_in',300)),
                     scope=d.get('scope',a.get('requested_scope',SCOPES)))
            self.vault.save(state)

    def set_organization(self, organization_id, alias='vonhalsky'):
        organization_id = str(uuid.UUID(organization_id))
        self.ensure_token(alias)
        a = self.raw(alias)
        try:
            with httpx.Client(timeout=40, follow_redirects=False, transport=self.transport) as client:
                r = client.get(BASE_URL+'/v1/organizations/'+organization_id+'/offers',
                    headers={'Authorization':'Bearer '+a['access_token']}, params={'limit':1})
        except httpx.RequestError:
            raise RuntimeError('Nie można sprawdzić organizacji von Halsky.') from None
        if not r.is_success:
            raise ValueError('Organizacja nie została potwierdzona: HTTP '+str(r.status_code))
        with self.vault.lock:
            state = self.vault.load()
            state['accounts'][alias]['organization_id'] = organization_id
            self.vault.save(state)
        return self.list()
