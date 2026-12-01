from urllib.parse import urlsplit

import httpx

from oms.credentials import Vault


def positive_id(value):
    if isinstance(value, bool) or not str(value).isascii() or not str(value).isdigit() or int(value) < 1:
        raise ValueError('Identyfikator musi być dodatnią liczbą całkowitą.')
    return int(value)


def validate_url(value):
    parsed = urlsplit(value)
    if (parsed.scheme != 'http' or parsed.hostname not in {'localhost', '127.0.0.1'}
            or parsed.port != 3001 or parsed.username or parsed.password
            or parsed.path not in {'', '/'} or parsed.query or parsed.fragment):
        raise ValueError('Dozwolony jest lokalny Chatwoot http://localhost:3001.')
    return value.rstrip('/')


class Chatwoot:
    def __init__(self, vault=None, transport=None):
        self.vault = vault if vault is not None else Vault('OMS-v2-Chatwoot-MCP')
        self.transport = transport

    def config(self):
        with self.vault.lock:
            config = self.vault.load()
        if not config.get('api_token'):
            raise ValueError('Brak konfiguracji Chatwoot. Uruchom python -m oms configure chatwoot connect.')
        validate_url(config['base_url'])
        positive_id(config['account_id'])
        return config

    def get(self, path, params=None):
        config = self.config()
        # Paths come only from the typed methods below, never from tool input.
        with httpx.Client(timeout=30, follow_redirects=False, trust_env=False,
                          transport=self.transport) as client:
            try:
                response = client.get(config['base_url'] + path,
                                      headers={'api_access_token': config['api_token']}, params=params)
            except httpx.RequestError:
                raise RuntimeError('Nie można połączyć się z lokalnym Chatwoot.') from None
        if response.status_code != 200:
            raise RuntimeError(f'Chatwoot HTTP {response.status_code}; odpowiedź i token zostały pominięte.')
        try:
            return self.redact(response.json(), config['api_token'])
        except ValueError:
            raise RuntimeError('Chatwoot zwrócił nieprawidłowy JSON.') from None

    @classmethod
    def redact(cls, value, token):
        if isinstance(value, dict):
            return {k: cls.redact(v, token) for k, v in value.items()
                    if not any(secret in k.lower() for secret in ('token', 'password', 'secret', 'authorization'))}
        if isinstance(value, list):
            return [cls.redact(v, token) for v in value]
        if isinstance(value, str):
            return value.replace(token, '[REDACTED]')
        return value

    def account_path(self):
        return f"/api/v1/accounts/{positive_id(self.config()['account_id'])}"

    def connection(self):
        config = self.config()
        profile = self.get('/api/v1/profile')
        if config['account_id'] not in [a.get('id') for a in profile.get('accounts', [])]:
            raise RuntimeError('Token nie ma dostępu do skonfigurowanego konta.')
        return {'connected': True, 'base_url': config['base_url'], 'account_id': config['account_id'],
                'email': profile.get('email'), 'user_id': profile.get('id')}

    def inboxes(self):
        return self.get(self.account_path() + '/inboxes')

    def conversations(self, status: str='all', page: int=1, inbox_id: int | None=None) -> dict:
        if status not in {'all', 'open', 'resolved', 'pending', 'snoozed'}:
            raise ValueError('Nieprawidłowy status rozmowy.')
        params = {'status': status, 'page': positive_id(page), 'assignee_type': 'all'}
        if inbox_id is not None:
            params['inbox_id'] = positive_id(inbox_id)
        return self.get(self.account_path() + '/conversations', params)

    def conversation(self, conversation_id: int) -> dict:
        return self.get(self.account_path() + f'/conversations/{positive_id(conversation_id)}')

    def messages(self, conversation_id: int, before: int | None=None) -> dict:
        params = {'before': positive_id(before)} if before is not None else None
        return self.get(self.account_path() + f'/conversations/{positive_id(conversation_id)}/messages', params)

    def contacts(self, query: str='', page: int=1) -> dict:
        params = {'page': positive_id(page)}
        if query:
            params['q'] = query
        return self.get(self.account_path() + ('/contacts/search' if query else '/contacts'), params)

    def contact(self, contact_id: int) -> dict:
        return self.get(self.account_path() + f'/contacts/{positive_id(contact_id)}')

    def contact_conversations(self, contact_id: int) -> dict:
        return self.get(self.account_path() + f'/contacts/{positive_id(contact_id)}/conversations')

    def reply_info(self, conversation_id: int) -> dict:
        from .reply_policy import CHAT_SOURCES, UNSUPPORTED
        attributes = self.conversation(conversation_id).get('additional_attributes', {})
        source = attributes.get('oms_source')
        active = source in CHAT_SOURCES and attributes.get('oms_sync_direction') == 'bidirectional'
        return {'conversation_id': positive_id(conversation_id), 'source': source,
                'source_account': attributes.get('oms_source_account'), 'public_replies_enabled': active,
                'private_notes_allowed': True,
                'instruction': 'Nowe publiczne odpowiedzi pracownika są obsługiwane przez kolejkę OMS.' if active
                else UNSUPPORTED.get(source, 'Moduł odpowiedzi nie jest aktywny dla tej rozmowy.'),
                'financial_actions_from_plain_text': False}
