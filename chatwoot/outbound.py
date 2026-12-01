"""Typed outbound adapters. No retries and no financial operations."""
import base64
import hashlib
import html
import json
import re
from pathlib import Path
from dataclasses import dataclass
from urllib.parse import quote

import httpx

ALLEGRO_ACCEPT = 'application/vnd.allegro.beta.v1+json'
ALLEGRO_MIMES = {'image/png', 'image/gif', 'image/bmp', 'image/tiff', 'image/jpeg', 'application/pdf'}
CHAT_SOURCES = {'allegro', 'empik', 'mediaexpert'}
UNSUPPORTED = {
    'aliexpress': 'AliExpress: czat IM nie ma uprawnień. Spory i zwroty wymagają osobnej akcji w panelu sprzedawcy; zwykła odpowiedź nie zmienia propozycji ani kwoty zwrotu.',
    'emag': 'eMAG: ten kanał importuje zgłoszenia i uwagi do zamówień. Brak podłączonego API odpowiedzi czatu. Odpowiedz w panelu eMAG.',
    'erli': 'Erli: ten kanał importuje komentarze i zwroty. Brak podłączonego API odpowiedzi czatu. Odpowiedz w panelu Erli.',
    'vonhalsky': 'InPost von Halsky: ten kanał importuje zgłoszenia. Brak podłączonego API odpowiedzi czatu. Odpowiedz w panelu marketplace.',
}


class LocalReject(Exception):
    """No customer message was submitted."""


class Rejected(Exception):
    """The provider explicitly rejected the write."""


class Uncertain(Exception):
    """A write may have succeeded. Never retry automatically."""


def segment(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}', value):
        raise LocalReject('Nieprawidłowy identyfikator wątku/załącznika.')
    return quote(value, safe='')


def decode_files(job):
    files = []
    attachments = job.get('attachments', [])
    if len(attachments) > 10:
        raise LocalReject('Lokalny limit to 10 załączników na wiadomość.')
    total = 0
    for item in attachments:
        try:
            raw = base64.b64decode(item['data'], validate=True)
        except (ValueError, KeyError):
            raise LocalReject('Nieprawidłowe dane załącznika.') from None
        total += len(raw)
        if len(raw) > 20 * 1024 * 1024 or total > 40 * 1024 * 1024:
            raise LocalReject('Załącznik przekracza 20 MB lub suma plików przekracza 40 MB.')
        if hashlib.sha256(raw).hexdigest() != item.get('sha256'):
            raise LocalReject('Suma kontrolna załącznika nie zgadza się.')
        name = item.get('name', '')
        if not name or re.search(r'[\r\n\x00/\\]', name):
            raise LocalReject('Nieprawidłowa nazwa załącznika.')
        files.append((name, raw, item.get('mime') or 'application/octet-stream'))
    return files


def validate_job(job, inbox_map):
    if job.get('private') is not False or job.get('imported') or job.get('sender_type') != 'User':
        raise LocalReject('Wysyłane mogą być tylko publiczne odpowiedzi pracownika, bez importowanej historii.')
    source, account = job.get('source'), job.get('source_account')
    if inbox_map.get((source, account)) != job.get('inbox_id'):
        raise LocalReject('Kanał nie odpowiada kontu marketplace.')
    expected = f'oms:{source}:{account}:{job.get("thread_id")}'
    if job.get('thread_key') != expected:
        raise LocalReject('Niezgodne mapowanie wątku. Wiadomość nie została wysłana.')
    if source not in CHAT_SOURCES:
        raise LocalReject(UNSUPPORTED.get(source, 'Ten kanał nie obsługuje odpowiedzi.'))
    segment(job['thread_id'])
    text = job.get('content') or ''
    if not isinstance(text, str):
        raise LocalReject('Nieprawidłowa treść wiadomości.')
    files = decode_files(job)
    if source == 'allegro':
        if len(text) > 2000 or (not text.strip() and not files):
            raise LocalReject('Allegro: maksymalnie 2000 znaków; wiadomość wymaga treści lub załącznika.')
        if any(mime not in ALLEGRO_MIMES for _, _, mime in files):
            raise LocalReject('Allegro obsługuje tutaj pliki PNG, GIF, BMP, TIFF, JPG i PDF.')
    elif not 3 <= len(text.strip()) <= 50000:
        raise LocalReject('Empik/Media Expert: treść odpowiedzi musi mieć od 3 do 50000 znaków.')
    return files


@dataclass
class Prepared:
    source: str
    job: dict
    files: list
    origin: str
    headers: dict
    body: dict
    params: dict


class Sender:
    def __init__(self, inbox_map, transport=None, allegro=None, empik=None, mediaexpert=None):
        self.inbox_map = inbox_map
        self.transport = transport
        self.allegro = allegro
        self.empik = empik
        self.mediaexpert = mediaexpert

    def request(self, method, url, *, write=False, **kwargs):
        try:
            with httpx.Client(timeout=60, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                response = client.request(method, url, **kwargs)
        except httpx.RequestError:
            if write:
                raise Uncertain('Utracono połączenie podczas wysyłki. Sprawdź wiadomości w panelu marketplace; brak automatycznej ponownej wysyłki.') from None
            raise LocalReject('Nie udało się sprawdzić wątku w marketplace. Nic nie wysłano.') from None
        if response.is_success:
            return response
        message = f'Marketplace zwrócił HTTP {response.status_code}.'
        if write and (response.status_code >= 500 or response.status_code in {408, 409} or response.is_redirect):
            raise Uncertain(message + ' Wynik niepewny; sprawdź w panelu marketplace.')
        if write:
            raise Rejected(message + ' Wiadomość została odrzucona; nie ponowiono wysyłki.')
        raise LocalReject(message + ' Nie wysłano wiadomości.')

    def prepare(self, job):
        files = validate_job(job, self.inbox_map)
        source, alias = job['source'], job['source_account']
        tid = segment(job['thread_id'])
        if source == 'allegro':
            if self.allegro is None:
                from oms.integrations.allegro.core import Allegro, Vault
                self.allegro = Allegro(Vault())
            # Refresh (if needed) and verify access to this account's thread.
            thread = self.allegro.get(alias, '/messaging/threads/' + tid, accept=ALLEGRO_ACCEPT)
            if str(thread.get('id')) != job['thread_id']:
                raise LocalReject('Allegro zwróciło inny wątek.')
            if thread.get('status') == 'CLOSED':
                raise LocalReject('Wątek Allegro jest zamknięty. Sprawdź go w panelu sprzedawcy.')
            with self.allegro.vault.lock:
                token = self.allegro.vault.load()['accounts'][alias]['token']['access_token']
            return Prepared(source, job, files, 'https://api.allegro.pl',
                            {'Authorization': 'Bearer ' + token, 'Accept': ALLEGRO_ACCEPT},
                            {'text': job.get('content') or '', 'attachments': []}, {})
        if source == 'empik':
            if self.empik is None:
                from oms.integrations.empik.gateway import Gateway
                self.empik = Gateway()
            gateway = self.empik
        else:
            if self.mediaexpert is None:
                from oms.integrations.mediaexpert.gateway import Gateway
                self.mediaexpert = Gateway()
            gateway = self.mediaexpert
        config = gateway.accounts.get(alias)
        gateway.validate_base_url(config['base_url'])
        receipt = gateway.read('M10', alias, path_params={'thread_id': job['thread_id']})
        if receipt.get('success') and 'data' not in receipt and receipt.get('response_file'):
            receipt['data'] = json.loads(Path(receipt['response_file']).read_text(encoding='utf-8'))['data']
        if not receipt.get('success') or not isinstance(receipt.get('data'), dict):
            raise LocalReject('Nie udało się sprawdzić odbiorców wątku Mirakl.')
        thread = receipt['data']
        if str(thread.get('id')) != job['thread_id']:
            raise LocalReject('Mirakl zwrócił inny wątek.')
        participants = thread.get('current_participants', [])
        shops = {str(p.get('id')) for p in participants if p.get('type') == 'SHOP'}
        if str(config['shop_id']) not in shops:
            raise LocalReject('Wątek nie potwierdza wybranego sklepu Mirakl.')
        customers = {str(p['id']) for p in participants if p.get('type') == 'CUSTOMER' and p.get('id')}
        if len(customers) == 1:
            recipients = [{'type': 'CUSTOMER', 'id': next(iter(customers))}]
        elif not customers and any(p.get('type') == 'OPERATOR' for p in participants):
            recipients = [{'type': 'OPERATOR'}]
        else:
            raise LocalReject('Nie można jednoznacznie ustalić odbiorcy. Odpowiedz w panelu marketplace.')
        body = {'body': html.escape(job['content']).replace('\n', '<br>'), 'to': recipients}
        if len(body['body']) > 50000:
            raise LocalReject('Treść Mirakl po formatowaniu przekracza limit 50000 znaków.')
        return Prepared(source, job, files, gateway.api_origin,
                        {'Authorization': config['api_key'], 'Accept': 'application/json'},
                        body, {'shop_id': config['shop_id']})

    def send(self, prepared):
        p = prepared
        tid = segment(p.job['thread_id'])
        if p.source == 'allegro':
            body = dict(p.body, attachments=[])
            # Attachment failures precede customer-message creation. No retries.
            for name, raw, mime in p.files:
                declaration = self.request('POST', p.origin + '/messaging/message-attachments', write=True,
                                           headers={**p.headers, 'Content-Type': ALLEGRO_ACCEPT},
                                           json={'filename': name, 'size': len(raw)})
                try:
                    attachment_id = segment(declaration.json()['id'])
                except (ValueError, KeyError, LocalReject):
                    raise Uncertain('Nieprawidłowe potwierdzenie załącznika Allegro.') from None
                self.request('PUT', p.origin + '/messaging/message-attachments/' + attachment_id,
                             write=True, headers={**p.headers, 'Content-Type': mime}, content=raw)
                body['attachments'].append({'id': attachment_id})
            response = self.request('POST', p.origin + '/messaging/threads/' + tid + '/messages',
                                    write=True, headers={**p.headers, 'Content-Type': ALLEGRO_ACCEPT}, json=body)
            try:
                data = response.json()
                remote_id = data['id']
                if data.get('thread', {}).get('id') != p.job['thread_id']:
                    raise ValueError('thread mismatch')
                if data.get('status') in {'REJECTED', 'ERROR'}:
                    raise Rejected('Allegro odrzuciło wiadomość.')
            except (ValueError, KeyError, TypeError):
                raise Uncertain('Brak jednoznacznego potwierdzenia Allegro. Sprawdź wątek przed ponowną wysyłką.') from None
        else:
            parts = [('message_input', (None, json.dumps(p.body, ensure_ascii=False), 'application/json'))]
            parts.extend(('files', (name, raw, mime)) for name, raw, mime in p.files)
            response = self.request('POST', p.origin + '/api/inbox/threads/' + tid + '/message',
                                    write=True, headers=p.headers, params=p.params, files=parts)
            try:
                data = response.json()
                remote_id = data['message_id']
                if data.get('thread_id') != p.job['thread_id']:
                    raise ValueError('thread mismatch')
            except (ValueError, KeyError, TypeError):
                raise Uncertain('Brak jednoznacznego potwierdzenia Mirakl. Sprawdź wątek przed ponowną wysyłką.') from None
        try:
            segment(remote_id)
        except LocalReject:
            raise Uncertain('Market zwrócił nieprawidłowy identyfikator wysłanej wiadomości.') from None
        return {'remote_id': remote_id, 'remote_status': data.get('status', 'ACCEPTED')}
