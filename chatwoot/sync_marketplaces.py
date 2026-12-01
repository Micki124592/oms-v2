"""Synchronize incoming marketplace threads, messages, RMAs, returns and attachments into local Chatwoot.

Run from OMS:
    .venv-allegro/Scripts/python.exe chatwoot/sync_marketplaces.py
"""
import argparse
import base64
import html
import json
import mimetypes
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from oms.config import existing_data, existing_root

from oms.integrations.aliexpress.core import Gateway as AliExpressGateway
from oms.integrations.allegro.core import API as ALLEGRO_API, Allegro, NoRedirect, Vault
from oms.integrations.emag.gateway import Gateway as EmagGateway
from oms.integrations.empik.gateway import Gateway as EmpikGateway
from oms.integrations.erli.gateway import Gateway as ErliGateway
from oms.integrations.mediaexpert.gateway import Gateway as MediaExpertGateway
from oms.integrations.vonhalsky.gateway import Gateway as VonHalskyGateway

SYNC_DIR = existing_data('chatwoot-sync')
ATTACH_DIR = SYNC_DIR / 'attachments'
STATE_FILE = SYNC_DIR / 'state.json'
MAP_FILE = existing_data('chatwoot_marketplaces.json')
ALLEGRO_BETA = 'application/vnd.allegro.beta.v1+json'
ALLEGRO_ACCOUNTS = ('onoplus_pl', 'dana24online', 'Direct2You')
EMAG_MARKETS = ('ro', 'bg', 'hu')

EMAG_RMA_STATUS = {
    1: 'Niekompletne (1)',
    2: 'Nowe (2)',
    3: 'Zaakceptowane (3)',
    4: 'Odrzucone (4)',
    5: 'Anulowane (5)',
    6: 'Odebrane (6)',
    7: 'Zakończone (7)',
}


class _HTMLTextExtractor(HTMLParser):
    BLOCK_TAGS = {'br', 'p', 'div', 'tr', 'li', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote'}
    SKIP_TAGS = {'head', 'style', 'script', 'title'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip_depth = 0
        self.current_href = None
        self.anchor_text = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        if t in {'br', 'hr'}:
            self.parts.append('\n')
        elif t == 'li':
            self.parts.append('\n- ')
        elif t == 'a':
            href = dict(attrs).get('href') or ''
            if href.startswith(('http://', 'https://')):
                self.current_href = href
                self.anchor_text = []

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in self.SKIP_TAGS and self.skip_depth > 0:
            self.skip_depth -= 1
            return
        if self.skip_depth:
            return
        if t == 'a' and self.current_href:
            text = ''.join(self.anchor_text).strip()
            if self.current_href not in text:
                self.parts.append(f' ({self.current_href})' if text else self.current_href)
            self.current_href = None
            self.anchor_text = []
        elif t in self.BLOCK_TAGS:
            self.parts.append('\n')

    def handle_data(self, data):
        if self.skip_depth:
            return
        self.parts.append(data)
        if self.current_href is not None:
            self.anchor_text.append(data)


def html_to_text(raw: str) -> str:
    if not raw:
        return ''
    text = raw
    if '<' in text and '>' in text:
        parser = _HTMLTextExtractor()
        try:
            parser.feed(text)
            parser.close()
            text = ''.join(parser.parts)
        except Exception:
            text = html.unescape(re.sub(r'<[^>]+>', ' ', text))
    else:
        text = html.unescape(text)
    text = text.replace('\xa0', ' ').replace('\u202f', ' ')
    lines = [re.sub(r'[ \t]+', ' ', line).strip() for line in text.splitlines()]
    cleaned = '\n'.join(lines)
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned).strip()
    return cleaned or '(brak treści)'


def to_iso8601(value: str | None, fallback: str | None = None) -> str:
    text = (value or '').strip()
    if not text:
        return fallback or datetime.now(timezone.utc).isoformat()
    if 'T' in text and (text.endswith('Z') or '+' in text[10:] or '-' in text[10:]):
        return text
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%d %b %Y, %H:%M', '%Y-%m-%d'):
        try:
            dt = datetime.strptime(text, fmt).replace(tzinfo=timezone.utc)
            return dt.isoformat()
        except ValueError:
            continue
    return fallback or datetime.now(timezone.utc).isoformat()


def unwrap_receipt_data(receipt: dict) -> dict | list:
    if 'data' in receipt:
        return receipt['data']
    if receipt.get('response_file'):
        return json.loads(Path(receipt['response_file']).read_text(encoding='utf-8')).get('data')
    return {}


def attachment_type(mime: str, filename: str) -> str:
    guessed = (mime or '').split(';')[0].strip().lower()
    if not guessed or guessed == 'application/octet-stream':
        guessed = (mimetypes.guess_type(filename)[0] or 'application/octet-stream').lower()
    if guessed.startswith('image/'):
        return 'image'
    if guessed.startswith('audio/'):
        return 'audio'
    if guessed.startswith('video/'):
        return 'video'
    return 'file'


def effective_mime(mime: str, filename: str) -> str:
    cleaned = (mime or '').split(';')[0].strip().lower()
    if not cleaned or cleaned == 'application/octet-stream':
        cleaned = (mimetypes.guess_type(filename)[0] or 'application/octet-stream').lower()
    return cleaned


def load_inbox_map():
    data = json.loads(MAP_FILE.read_text(encoding='utf-8'))
    mapping = {}
    for item in data['inboxes']:
        mapping[(item['marketplace'], item['account'])] = item['inbox_id']
    return data['account_id'], mapping


def download_mirakl_attachment(gateway, source: str, account: str, att_id: str, filename: str) -> dict:
    cache_dir = ATTACH_DIR / f'{source}-{account}'
    cache_dir.mkdir(parents=True, exist_ok=True)
    safe_id = re.sub(r'[^a-zA-Z0-9_.-]', '_', att_id)
    bin_path = cache_dir / f'{safe_id}.bin'
    meta_path = cache_dir / f'{safe_id}.json'
    if bin_path.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding='utf-8'))
        raw = bin_path.read_bytes()
        mime = effective_mime(meta.get('content_type', ''), filename)
    else:
        receipt = gateway.read('M13', account=account, path_params={'attachment_id': att_id},
                               accept='application/octet-stream')
        if not receipt.get('success') or not receipt.get('file'):
            raise RuntimeError(f'Nie udało się pobrać załącznika Mirakl {att_id}.')
        raw = Path(receipt['file']).read_bytes()
        mime = effective_mime(receipt.get('content_type', ''), filename)
        bin_path.write_bytes(raw)
        meta_path.write_text(json.dumps({'content_type': mime, 'name': filename}, ensure_ascii=False), encoding='utf-8')
    return {
        'name': filename or f'{safe_id}.bin',
        'mime': mime,
        'type': attachment_type(mime, filename),
        'data': base64.b64encode(raw).decode('ascii'),
    }


def build_mirakl_threads(source: str, account: str, inbox_id: int, raw_threads: list, gateway) -> list:
    normalized = []
    for t in raw_threads:
        tid = str(t['id'])
        participants = (t.get('authorized_participants') or []) + (t.get('current_participants') or [])
        customers = [p for p in participants if p.get('type') == 'CUSTOMER']
        if customers:
            cust_id = str(customers[0].get('id') or tid)
            cust_name = (customers[0].get('display_name') or '').strip() or 'Klient marketplace'
        else:
            cust_id = f'thread-{tid}'
            cust_name = 'Klient marketplace'
        metadata = t.get('metadata') or {}
        reply_needed = metadata.get('shop_reply_needed_since')
        closed = reply_needed is None
        topic = (t.get('topic') or {}).get('value')
        entities = t.get('entities') or []
        messages = []
        for m in t.get('messages') or []:
            mid = str(m['id'])
            sender_info = m.get('from') or {}
            sender_type = sender_info.get('type') or ''
            org_type = (sender_info.get('organization_details') or {}).get('type') or ''
            direction = 'outgoing' if (sender_type == 'SHOP_USER' or org_type == 'SHOP') else 'incoming'
            text = html_to_text(m.get('body') or '')
            if sender_type == 'OPERATOR_USER' or org_type == 'OPERATOR':
                text = f'[Operator] {text}'
            atts = []
            for a in m.get('attachments') or []:
                atts.append(download_mirakl_attachment(gateway, source, account, str(a['id']), a.get('name') or 'zalacznik'))
            messages.append({
                'id': mid,
                'at': m['date_created'],
                'direction': direction,
                'content': text,
                'sender': sender_info.get('display_name') or sender_type or 'unknown',
                'attachments': atts,
            })
        if not messages:
            continue
        normalized.append({
            'inbox_id': inbox_id,
            'key': f'oms:{source}:{account}:{tid}',
            'contact_key': f'oms:{source}:{account}:contact:{cust_id}',
            'contact_name': cust_name,
            'closed': closed,
            'unread': False,
            'source': source,
            'source_account': account,
            'id': tid,
            'subject': topic,
            'entities': entities,
            'messages': messages,
        })
    return normalized


def download_allegro_attachment(allegro: Allegro, alias: str, att: dict) -> dict | None:
    status = att.get('status')
    url = att.get('url') or ''
    if status in {'UNSAFE', 'EXPIRED'} or not url:
        return None
    att_id = url.rstrip('/').split('/')[-1]
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,120}', att_id):
        return None
    filename = att.get('fileName') or f'{att_id}.bin'
    cache_dir = ATTACH_DIR / f'allegro-{alias}'
    cache_dir.mkdir(parents=True, exist_ok=True)
    bin_path = cache_dir / f'{att_id}.bin'
    meta_path = cache_dir / f'{att_id}.json'
    if bin_path.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding='utf-8'))
        raw = bin_path.read_bytes()
        mime = effective_mime(meta.get('mime', ''), filename)
    else:
        with allegro.vault.lock:
            state = allegro.vault.load()
            account = state.get('accounts', {}).get(alias, {})
            token = account.get('token')
            if not token:
                raise ValueError(f'Konto Allegro {alias} nie jest połączone.')
            if token['expires_at'] <= time.time() + 60:
                result = allegro.oauth(state, '/token', {'grant_type': 'refresh_token', 'refresh_token': token['refresh_token']})
                token = account['token'] = allegro.token(result)
                allegro.vault.save(state)
            req = Request(
                f'{ALLEGRO_API}/messaging/message-attachments/{att_id}',
                headers={'Authorization': 'Bearer ' + token['access_token'], 'Accept': '*/*'},
            )
            try:
                with build_opener(NoRedirect()).open(req, timeout=30) as resp:
                    raw = resp.read()
                    content_type = resp.headers.get('Content-Type', '')
            except (HTTPError, URLError):
                return None
        mime = effective_mime(att.get('mimeType') or content_type, filename)
        bin_path.write_bytes(raw)
        meta_path.write_text(json.dumps({'mime': mime, 'name': filename}, ensure_ascii=False), encoding='utf-8')
    if len(raw) > 20 * 1024 * 1024:
        return None
    return {
        'name': filename,
        'mime': mime,
        'type': attachment_type(mime, filename),
        'data': base64.b64encode(raw).decode('ascii'),
    }


def fetch_allegro_account_threads(allegro: Allegro, alias: str, days: int = 90,
                                  include_older_unread: bool = True, since_iso: str | None = None) -> list:
    cutoff = since_iso or (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    by_id = {}
    ordered_ids = []

    if include_older_unread:
        params = {'limit': 20, 'read': 'false'}
        while True:
            res = allegro.get(alias, '/messaging/threads', params, accept=ALLEGRO_BETA)
            for t in res.get('threads', []):
                if t['id'] not in by_id:
                    ordered_ids.append(t['id'])
                by_id[t['id']] = t
            np = (res.get('nextPage') or {}).get('id')
            if not np:
                break
            params = {'limit': 20, 'read': 'false', 'page.id': np}

    params = {'limit': 20}
    while True:
        res = allegro.get(alias, '/messaging/threads', params, accept=ALLEGRO_BETA)
        batch = res.get('threads', [])
        if not batch:
            break
        reached_older = False
        for t in batch:
            dt = t.get('lastMessageDateTime') or ''
            if dt >= cutoff or (include_older_unread and not t.get('read', True)):
                if t['id'] not in by_id:
                    ordered_ids.append(t['id'])
                by_id[t['id']] = t
            if dt and dt < cutoff:
                reached_older = True
        np = (res.get('nextPage') or {}).get('id')
        if not np or reached_older:
            break
        params = {'limit': 20, 'page.id': np}

    threads = []
    for tid in ordered_ids:
        t = dict(by_id[tid])
        msgs = []
        m_params = {'limit': 20}
        while True:
            m_res = allegro.get(alias, f'/messaging/threads/{tid}/messages', m_params, accept=ALLEGRO_BETA)
            batch = m_res.get('messages', [])
            msgs.extend(batch)
            np = (m_res.get('nextPage') or {}).get('id')
            if not np or not batch:
                break
            m_params = {'limit': 20, 'page.id': np}
        t['messages'] = msgs
        threads.append(t)
    return threads


def build_allegro_threads(alias: str, inbox_id: int, raw_threads: list, allegro: Allegro) -> list:
    normalized = []
    alias_cf = alias.casefold()
    for t in raw_threads:
        tid = str(t['id'])
        participants = t.get('participants') or []
        other_logins = [
            p.get('login') for p in participants
            if p.get('login') and p.get('login').casefold() != alias_cf and p.get('role') != 'SELLER'
        ]
        if not other_logins:
            for m in t.get('messages') or []:
                author = m.get('author') or {}
                login = author.get('login')
                if login and login.casefold() != alias_cf and author.get('role') != 'SELLER':
                    other_logins.append(login)
                    break
        buyer_login = other_logins[0] if other_logins else f'allegro-{tid[:12]}'
        entities = []
        seen_entities = set()
        for o in t.get('orders') or []:
            oid = o.get('id')
            if oid and ('ORDER', oid) not in seen_entities:
                seen_entities.add(('ORDER', oid))
                entities.append({'type': 'ALLEGRO_ORDER', 'id': oid, 'label': oid})
            for off in o.get('offers') or []:
                ofid = off.get('id')
                if ofid and ('OFFER', ofid) not in seen_entities:
                    seen_entities.add(('OFFER', ofid))
                    entities.append({'type': 'ALLEGRO_OFFER', 'id': ofid, 'label': ofid})

        subject = t.get('subType')
        messages = []
        for m in t.get('messages') or []:
            mid = str(m['id'])
            author = m.get('author') or {}
            role = author.get('role') or ''
            login = author.get('login') or ''
            is_seller = role == 'SELLER' or (login and login.casefold() == alias_cf)
            direction = 'outgoing' if is_seller else 'incoming'
            text = (m.get('text') or '').strip()
            if role in {'CHATBOT', 'SYSTEM', 'CONSULTANT', 'ADMIN'}:
                prefix = f'[{role}] ' if not login else f'[{role}: {login}] '
                text = prefix + text if text else prefix.strip()
            if not subject and m.get('subject'):
                subject = m['subject']
            rel = m.get('relatesTo') or {}
            rel_order = (rel.get('order') or {}).get('id')
            if rel_order and ('ORDER', rel_order) not in seen_entities:
                seen_entities.add(('ORDER', rel_order))
                entities.append({'type': 'ALLEGRO_ORDER', 'id': rel_order, 'label': rel_order})
            rel_offer = (rel.get('offer') or {}).get('id')
            if rel_offer and ('OFFER', rel_offer) not in seen_entities:
                seen_entities.add(('OFFER', rel_offer))
                entities.append({'type': 'ALLEGRO_OFFER', 'id': rel_offer, 'label': rel_offer})

            atts = []
            for a in m.get('attachments') or []:
                downloaded = download_allegro_attachment(allegro, alias, a)
                if downloaded:
                    atts.append(downloaded)
            if not text and not atts:
                text = '(załącznik / wiadomość systemowa)'
            messages.append({
                'id': mid,
                'at': m['createdAt'],
                'direction': direction,
                'content': text,
                'sender': login or role or 'unknown',
                'attachments': atts,
            })
        if not messages:
            continue
        normalized.append({
            'inbox_id': inbox_id,
            'key': f'oms:allegro:{alias}:{tid}',
            'contact_key': f'oms:allegro:{alias}:contact:{buyer_login}',
            'contact_name': buyer_login,
            'closed': t.get('status') == 'CLOSED',
            'unread': not t.get('read', True),
            'source': 'allegro',
            'source_account': alias,
            'id': tid,
            'subject': subject,
            'entities': entities,
            'messages': messages,
        })
    return normalized


def fetch_and_build_emag_threads(emag_gw: EmagGateway, market: str, inbox_id: int, incremental: bool = False) -> list:
    by_rma_id = {}
    body = {'currentPage': 1, 'itemsPerPage': 50 if incremental else 100}
    if incremental:
        body['date_start'] = (datetime.now(timezone.utc) - timedelta(days=14)).strftime('%Y-%m-%d 00:00:00')
    res = unwrap_receipt_data(emag_gw.read('readRMA', market=market, body=body))
    for r in (res or {}).get('results') or []:
        by_rma_id[r['emag_id']] = r

    # Also ensure any currently open RMAs (statuses 1, 2, 3, 6) are included
    for st in (1, 2, 3, 6):
        st_res = unwrap_receipt_data(emag_gw.read('readRMA', market=market, body={'request_status': st, 'currentPage': 1, 'itemsPerPage': 50}))
        for r in (st_res or {}).get('results') or []:
            by_rma_id[r['emag_id']] = r

    normalized = []
    for emag_id, rma in by_rma_id.items():
        rid = str(emag_id)
        order_id = str(rma.get('order_id') or '')
        cust_name = (rma.get('customer_name') or '').strip() or f'Klient eMAG ({market.upper()})'
        cust_phone = (rma.get('customer_phone') or '').strip() or f'rma-{rid}'
        status_code = rma.get('request_status')
        status_label = EMAG_RMA_STATUS.get(status_code, str(status_code))
        closed = status_code in {4, 5, 7}
        created_iso = to_iso8601(rma.get('date'))

        lines = [
            f'[Zgłoszenie zwrotu/reklamacji eMAG RMA #{rid}]',
            f'Zamówienie: #{order_id}',
            f'Status RMA: {status_label}',
        ]
        if rma.get('observations'):
            lines.append(f"Uwagi klienta: {rma['observations'].strip()}")
        for p in rma.get('products') or []:
            p_line = f"- {p.get('quantity', 1)}x {p.get('product_name', '')} (ID: {p.get('product_id', '')}, powód: {p.get('return_reason', '')})"
            lines.append(p_line)
            if p.get('observations'):
                lines.append(f"  Wiadomość klienta dot. produktu: {p['observations'].strip()}")
            if p.get('diagnostic'):
                lines.append(f"  Diagnoza: {p['diagnostic']}")

        messages = [{
            'id': f'rma-init-{rid}',
            'at': created_iso,
            'direction': 'incoming',
            'content': '\n'.join(lines),
            'sender': cust_name,
            'attachments': [],
        }]

        for idx, hist in enumerate(rma.get('request_history') or []):
            action = (hist.get('action') or '').strip()
            user = (hist.get('user') or 'System').strip()
            if not action or action == 'Return request was created with status New':
                continue
            hist_iso = to_iso8601(hist.get('date'), fallback=created_iso)
            is_seller = user.lower() != 'system'
            messages.append({
                'id': f"rma-hist-{rid}-{idx}-{abs(hash(action + hist_iso)) % 1000000}",
                'at': hist_iso,
                'direction': 'outgoing' if is_seller else 'incoming',
                'content': f'[{user}] {action}',
                'sender': user,
                'attachments': [],
            })

        entities = [{'type': 'EMAG_RMA', 'id': rid, 'label': f'RMA {rid}'}]
        if order_id:
            entities.insert(0, {'type': 'EMAG_ORDER', 'id': order_id, 'label': order_id})

        normalized.append({
            'inbox_id': inbox_id,
            'key': f'oms:emag:{market}:rma:{rid}',
            'contact_key': f'oms:emag:{market}:contact:{cust_phone}',
            'contact_name': cust_name,
            'closed': closed,
            'unread': False,
            'source': 'emag',
            'source_account': market,
            'id': rid,
            'subject': f'RMA #{rid} (zam. #{order_id})',
            'entities': entities,
            'messages': messages,
        })

    # Check recent orders for non-empty customer observations
    ord_res = unwrap_receipt_data(emag_gw.read('readOrders', market=market, body={'currentPage': 1, 'itemsPerPage': 50}))
    for o in (ord_res or {}).get('results') or []:
        obs = (o.get('observation') or '').strip()
        if not obs:
            continue
        oid = str(o['id'])
        cust = o.get('customer') or {}
        cname = (cust.get('name') or '').strip() or f'Klient eMAG ({market.upper()})'
        cphone = (cust.get('phone_1') or cust.get('code') or oid)
        o_iso = to_iso8601(o.get('date'))
        normalized.append({
            'inbox_id': inbox_id,
            'key': f'oms:emag:{market}:order:{oid}',
            'contact_key': f'oms:emag:{market}:contact:{cphone}',
            'contact_name': cname,
            'closed': o.get('status') in {4, 5},
            'unread': False,
            'source': 'emag',
            'source_account': market,
            'id': oid,
            'subject': f'Uwagi do zamówienia #{oid}',
            'entities': [{'type': 'EMAG_ORDER', 'id': oid, 'label': oid}],
            'messages': [{
                'id': f'order-obs-{oid}',
                'at': o_iso,
                'direction': 'incoming',
                'content': f'[Uwaga klienta do zamówienia #{oid}]\n{obs}',
                'sender': cname,
                'attachments': [],
            }],
        })
    return normalized


def fetch_and_build_erli_threads(erli_gw: ErliGateway, inbox_id: int, incremental: bool = False) -> list:
    orders = []
    if incremental:
        r = erli_gw.read('post_orders_search', 'erli', body={'pagination': {'sortField': 'updated', 'order': 'DESC', 'limit': 50}})
        orders = unwrap_receipt_data(r) or []
    else:
        after = None
        for _ in range(5):
            pag = {'sortField': 'created', 'order': 'DESC', 'limit': 200}
            if after:
                pag['after'] = after
            r = erli_gw.read('post_orders_search', 'erli', body={
                'pagination': pag,
                'filter': {'field': 'created', 'operator': '>=', 'value': '2026-01-01T00:00:00.000Z'},
            })
            batch = unwrap_receipt_data(r) or []
            if not batch:
                break
            orders.extend(batch)
            after = batch[-1].get('cursor')
            if len(batch) < 200 or not after:
                break

    normalized = []
    recent_cutoff = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
    for o in orders:
        comment = (o.get('comment') or '').strip()
        returns = o.get('returns') or []
        if not comment and not returns:
            continue
        oid = str(o['id'])
        user = o.get('user') or {}
        addr = user.get('deliveryAddress') or user.get('invoiceAddress') or {}
        cname = f"{addr.get('firstName', '')} {addr.get('lastName', '')}".strip() or user.get('email') or 'Klient Erli'
        ckey = user.get('email') or addr.get('phone') or oid
        items = o.get('items') or []
        items_desc = ', '.join(f"{it.get('quantity', 1)}x {it.get('name', '')}" for it in items)

        messages = []
        if comment:
            messages.append({
                'id': f'erli-comment-{oid}',
                'at': o['created'],
                'direction': 'incoming',
                'content': f'[Wiadomość kupującego do zamówienia #{oid}]\n{comment}\n\nProdukty: {items_desc}',
                'sender': cname,
                'attachments': [],
            })
        for idx, ret in enumerate(returns):
            ret_at = ret.get('created') or o.get('updated') or o['created']
            ret_items = []
            for rit in ret.get('items') or []:
                item_idx = rit.get('index', 0)
                prod_name = items[item_idx].get('name', '') if 0 <= item_idx < len(items) else f'pozycja {item_idx}'
                ret_items.append(f"{rit.get('quantity', 1)}x {prod_name}")
            bank = ret.get('bankAccount') or {}
            messages.append({
                'id': f'erli-return-{oid}-{idx}',
                'at': ret_at,
                'direction': 'incoming',
                'content': (
                    f"[Zgłoszenie zwrotu Erli do zamówienia #{oid}]\n"
                    f"Powód: {ret.get('reason', 'brak')}\n"
                    f"Zwracane pozycje: {', '.join(ret_items) or items_desc}\n"
                    f"Dane do zwrotu: {bank.get('name', '')} ({bank.get('number', '')})"
                ).strip(),
                'sender': cname,
                'attachments': [],
            })

        is_recent_return = any((r.get('created') or '') >= recent_cutoff for r in returns)
        is_open_order = o.get('sellerStatus') in {'new', 'waitingForPayment', 'readyToProcess'}
        closed = not (is_open_order or is_recent_return)

        entities = [{'type': 'ERLI_ORDER', 'id': oid, 'label': oid}]
        if o.get('externalOrderId'):
            entities.append({'type': 'SELLASIST_ORDER', 'id': str(o['externalOrderId']), 'label': str(o['externalOrderId'])})

        normalized.append({
            'inbox_id': inbox_id,
            'key': f'oms:erli:erli:{oid}',
            'contact_key': f'oms:erli:erli:contact:{ckey}',
            'contact_name': cname,
            'closed': closed,
            'unread': False,
            'source': 'erli',
            'source_account': 'erli',
            'id': oid,
            'subject': f"Zamówienie Erli #{oid}",
            'entities': entities,
            'messages': messages,
        })
    return normalized


def fetch_and_build_vonhalsky_threads(vh_gw: VonHalskyGateway, inbox_id: int) -> list:
    normalized = []

    # 1. Returns (V2)
    ret_data = unwrap_receipt_data(vh_gw.read('getReturnsForOrganizationV2')) or {}
    for ret in ret_data.get('items') or []:
        rid = str(ret['id'])
        order_id = str(ret.get('orderId') or '')
        display_id = ret.get('displayId') or rid
        client = ret.get('client') or {}
        cname = f"{client.get('firstName', '')} {client.get('lastName', '')}".strip() or 'Klient InPost'
        ckey = client.get('email') or client.get('phoneNumber') or rid
        status = ret.get('status') or 'UNKNOWN'
        closed = status in {'ACCEPTED', 'REJECTED', 'CLOSED', 'COMPLETED', 'REFUNDED'}
        lines = [
            f'[Zgłoszenie zwrotu InPost Pay {display_id}]',
            f'Zamówienie: #{order_id} | Status: {status}',
        ]
        if ret.get('description'):
            lines.append(f"Opis klienta: {ret['description']}")
        for ol in ret.get('orderLines') or []:
            prod = ((ol.get('offer') or {}).get('product') or {})
            lines.append(f"- {prod.get('quantity', 1)}x {prod.get('name', '')} (powód: {prod.get('returnReason', '')})")
        if ret.get('trackingNumber'):
            lines.append(f"Nr przesyłki zwrotnej: {ret['trackingNumber']}")

        entities = [{'type': 'VONHALSKY_RETURN', 'id': rid, 'label': display_id}]
        if order_id:
            entities.insert(0, {'type': 'VONHALSKY_ORDER', 'id': order_id, 'label': order_id})

        normalized.append({
            'inbox_id': inbox_id,
            'key': f'oms:vonhalsky:vonhalsky:return:{rid}',
            'contact_key': f'oms:vonhalsky:vonhalsky:contact:{ckey}',
            'contact_name': cname,
            'closed': closed,
            'unread': False,
            'source': 'vonhalsky',
            'source_account': 'vonhalsky',
            'id': rid,
            'subject': f'Zwrot {display_id} (zam. #{order_id})',
            'entities': entities,
            'messages': [{
                'id': f'vh-ret-{rid}',
                'at': ret.get('createdAt') or datetime.now(timezone.utc).isoformat(),
                'direction': 'incoming',
                'content': '\n'.join(lines),
                'sender': cname,
                'attachments': [],
            }],
        })

    # 2. Claims (V1)
    cl_data = unwrap_receipt_data(vh_gw.read('getClaimsForOrganizationV1')) or {}
    for cl in cl_data.get('items') or []:
        cid = str(cl.get('id') or cl.get('claimId'))
        order_id = str(cl.get('orderId') or '')
        client = cl.get('client') or cl.get('customer') or {}
        cname = f"{client.get('firstName', '')} {client.get('lastName', '')}".strip() or 'Klient InPost'
        ckey = client.get('email') or client.get('phoneNumber') or cid
        status = cl.get('status') or 'OPEN'
        closed = status in {'RESOLVED', 'REJECTED', 'CLOSED'}
        normalized.append({
            'inbox_id': inbox_id,
            'key': f'oms:vonhalsky:vonhalsky:claim:{cid}',
            'contact_key': f'oms:vonhalsky:vonhalsky:contact:{ckey}',
            'contact_name': cname,
            'closed': closed,
            'unread': False,
            'source': 'vonhalsky',
            'source_account': 'vonhalsky',
            'id': cid,
            'subject': f'Reklamacja #{cid} (zam. #{order_id})',
            'entities': [{'type': 'VONHALSKY_ORDER', 'id': order_id, 'label': order_id}],
            'messages': [{
                'id': f'vh-claim-{cid}',
                'at': cl.get('createdAt') or datetime.now(timezone.utc).isoformat(),
                'direction': 'incoming',
                'content': f"[Reklamacja InPost #{cid}]\nZamówienie: #{order_id}\nStatus: {status}\nOpis: {cl.get('description') or cl.get('reason') or ''}",
                'sender': cname,
                'attachments': [],
            }],
        })

    # 3. Orders with customer comment
    ord_data = unwrap_receipt_data(vh_gw.read('getOrdersV1', query={'limit': 30, 'offset': 0})) or {}
    for o in ord_data.get('data') or []:
        comment = (o.get('comment') or '').strip()
        courier_note = ((o.get('delivery') or {}).get('courierNote') or '').strip()
        if not comment and not courier_note:
            continue
        oid = str(o['id'])
        cust = o.get('customer') or {}
        cname = f"{cust.get('firstName', '')} {cust.get('lastName', '')}".strip() or 'Klient InPost'
        ckey = cust.get('email') or cust.get('phoneNumber') or oid
        note_text = '\n'.join(filter(None, [
            f'Komentarz klienta: {comment}' if comment else '',
            f'Notatka dla kuriera: {courier_note}' if courier_note else '',
        ]))
        normalized.append({
            'inbox_id': inbox_id,
            'key': f'oms:vonhalsky:vonhalsky:order:{oid}',
            'contact_key': f'oms:vonhalsky:vonhalsky:contact:{ckey}',
            'contact_name': cname,
            'closed': o.get('status') in {'COMPLETED', 'CANCELLED', 'REFUSED'},
            'unread': False,
            'source': 'vonhalsky',
            'source_account': 'vonhalsky',
            'id': oid,
            'subject': f'Uwagi do zamówienia #{oid}',
            'entities': [{'type': 'VONHALSKY_ORDER', 'id': oid, 'label': oid}],
            'messages': [{
                'id': f'vh-ord-comment-{oid}',
                'at': o.get('createdAt') or datetime.now(timezone.utc).isoformat(),
                'direction': 'incoming',
                'content': f'[Zamówienie InPost #{oid}]\n{note_text}',
                'sender': cname,
                'attachments': [],
            }],
        })
    return normalized


def fetch_and_build_aliexpress_threads(ali_gw: AliExpressGateway, inbox_id: int, days: int = 90, incremental: bool = False) -> list:
    normalized = []

    # 1. Disputes / Returns via aliexpress.issue.issuelist.get & aliexpress.issue.detail.get
    statuses = ['processing'] if incremental else ['processing', 'finish', 'canceled_issue']
    issues = []
    seen_issues = set()
    for st in statuses:
        resp = unwrap_receipt_data(ali_gw.read('aliexpress.issue.issuelist.get', {
            'query_dto': {'current_page': 1, 'page_size': 50, 'issue_status': st}
        })) or {}
        unwrapped = resp.get('aliexpress_issue_issuelist_get_response') or resp
        for item in unwrapped.get('data_list') or []:
            iid = str(item.get('issue_id') or '')
            if iid and iid not in seen_issues:
                seen_issues.add(iid)
                issues.append(item)

    for idx, issue in enumerate(issues):
        iid = str(issue.get('issue_id'))
        buyer_login = str(issue.get('buyer_login_id') or '')
        order_id = str(issue.get('order_id') or issue.get('parent_order_id') or '')
        status = str(issue.get('issue_status') or '')
        closed = status != 'processing'
        created_iso = to_iso8601(issue.get('gmt_create'))
        mod_iso = to_iso8601(issue.get('gmt_modified'), fallback=created_iso)

        detail = {}
        # Fetch rich details for all active disputes and the 25 most recent closed disputes
        if (not closed or idx < 25) and buyer_login:
            try:
                d_resp = unwrap_receipt_data(ali_gw.read('aliexpress.issue.detail.get', {
                    'issue_id': iid,
                    'buyer_login_id': buyer_login,
                })) or {}
                d_unwrapped = d_resp.get('aliexpress_issue_detail_get_response') or d_resp
                detail = d_unwrapped.get('result_object') or {}
            except Exception:
                detail = {}

        reason = issue.get('reason_english') or issue.get('reason_chinese') or 'Spór / zwrot'
        product_name = detail.get('product_name') or ''
        refund_max = detail.get('refund_money_max_local') or detail.get('refund_money_max') or ''
        refund_curr = detail.get('refund_money_max_local_currency') or detail.get('refund_money_max_currency') or ''
        return_no = detail.get('buyer_return_no') or ''
        return_carrier = detail.get('buyer_return_logistics_company') or ''

        header_lines = [
            f'[Spór / Zwrot AliExpress #{iid}]',
            f'Zamówienie: #{order_id}',
            f'Status: {status}',
            f'Powód: {reason}',
        ]
        if product_name:
            header_lines.append(f'Produkt: {product_name}')
        if refund_max:
            header_lines.append(f'Kwota zwrotu: {refund_max} {refund_curr}'.strip())
        if return_no:
            header_lines.append(f'Przesyłka zwrotna: {return_carrier} {return_no}'.strip())

        messages = [{
            'id': f'ali-issue-init-{iid}',
            'at': created_iso,
            'direction': 'incoming',
            'content': '\n'.join(header_lines),
            'sender': buyer_login or f'Klient AliExpress #{order_id}',
            'attachments': [],
        }]

        for sol in detail.get('buyer_solution_list') or []:
            sol_id = str(sol.get('id') or sol.get('gmt_create') or 'sol')
            sol_content = (sol.get('content') or '').strip()
            sol_type = sol.get('solution_type') or ''
            sol_owner = (sol.get('solution_owner') or 'buyer').lower()
            sol_money = sol.get('refund_money_post') or sol.get('refund_money') or ''
            sol_curr = sol.get('refund_money_post_currency') or sol.get('refund_money_currency') or ''
            lines = [f'[Propozycja ({sol_owner}): {sol_type}]']
            if sol_money:
                lines.append(f'Kwota: {sol_money} {sol_curr}'.strip())
            if sol_content:
                lines.append(f'Wiadomość klienta: {sol_content}')
            messages.append({
                'id': f'ali-issue-sol-{iid}-{sol_id}',
                'at': to_iso8601(sol.get('gmt_create'), fallback=created_iso),
                'direction': 'outgoing' if sol_owner == 'seller' else 'incoming',
                'content': '\n'.join(lines),
                'sender': 'Sprzedawca' if sol_owner == 'seller' else (buyer_login or 'Kupujący'),
                'attachments': [],
            })

        for idx_p, proc in enumerate(detail.get('process_dto_list') or []):
            p_content = (proc.get('content') or '').strip()
            p_action = proc.get('action_type') or ''
            p_member = (proc.get('submit_member_type') or '').lower()
            if not p_content and not p_action:
                continue
            p_at = to_iso8601(proc.get('gmt_create'), fallback=mod_iso)
            messages.append({
                'id': f'ali-issue-proc-{iid}-{idx_p}-{proc.get("gmt_create", "")}',
                'at': p_at,
                'direction': 'outgoing' if p_member == 'seller' else 'incoming',
                'content': f'[{p_member.upper() or "SYSTEM"} · {p_action}]\n{p_content}'.strip(),
                'sender': 'Sprzedawca' if p_member == 'seller' else (buyer_login if p_member == 'buyer' else 'AliExpress'),
                'attachments': [],
            })

        entities = [{'type': 'ALIEXPRESS_ISSUE', 'id': iid, 'label': iid}]
        if order_id:
            entities.insert(0, {'type': 'ALIEXPRESS_ORDER', 'id': order_id, 'label': order_id})

        normalized.append({
            'inbox_id': inbox_id,
            'key': f'oms:aliexpress:aliexpress:issue:{iid}',
            'contact_key': f'oms:aliexpress:aliexpress:contact:{buyer_login or order_id or iid}',
            'contact_name': buyer_login or f'Klient AliExpress #{order_id}',
            'closed': closed,
            'unread': not closed,
            'source': 'aliexpress',
            'source_account': 'aliexpress',
            'id': iid,
            'subject': f'Spór #{iid} — {reason} (zam. #{order_id})',
            'entities': entities,
            'messages': messages,
        })

    # 2. Recent/active orders with buyer memo or order messages
    lookback = 7 if incremental else days
    start = (datetime.now(ZoneInfo('America/Los_Angeles')) - timedelta(days=lookback)).strftime('%Y-%m-%d %H:%M:%S')
    ao = ali_gw.orders(page=1, page_size=50, filters={'create_date_start': start})
    a_data = unwrap_receipt_data(ao) or {}
    res = (a_data.get('aliexpress_solution_order_get_response') or a_data).get('result') or {}
    tlist = res.get('target_list') or []
    if isinstance(tlist, dict):
        tlist = tlist.get('order_dto', [])

    candidates = [
        o for o in tlist
        if o.get('memo') or o.get('buyer_memo')
        or o.get('order_status') in {'WAIT_SELLER_SEND_GOODS', 'IN_ISSUE'}
    ]
    for o in candidates[:20]:
        oid = str(o['order_id'])
        info_resp = unwrap_receipt_data(ali_gw.read('aliexpress.solution.order.info.get', {'param1': {'order_id': oid}})) or {}
        idata = (((info_resp.get('aliexpress_solution_order_info_get_response') or info_resp).get('result') or {}).get('data')) or {}
        memo = (idata.get('memo') or o.get('memo') or o.get('buyer_memo') or '').strip()
        msg_list = idata.get('order_msg_list') or []
        if isinstance(msg_list, dict):
            msg_list = msg_list.get('order_msg_dto') or []
        if not memo and not msg_list:
            continue

        buyer_name = (idata.get('buyer_signer_fullname') or o.get('buyer_signer_fullname') or o.get('buyer_login_id') or f'AliExpress {oid}').strip()
        buyer_key = o.get('buyer_login_id') or idata.get('buyerloginid') or oid
        created_iso = to_iso8601(idata.get('gmt_create') or o.get('gmt_create'))
        messages = []
        if memo:
            messages.append({
                'id': f'ali-memo-{oid}',
                'at': created_iso,
                'direction': 'incoming',
                'content': f'[Uwaga kupującego do zamówienia AliExpress #{oid}]\n{memo}',
                'sender': buyer_name,
                'attachments': [],
            })
        for m in msg_list:
            mid = str(m.get('id') or f"{oid}-{m.get('gmt_create', '')}")
            poster = (m.get('poster') or '').lower()
            messages.append({
                'id': f'ali-msg-{mid}',
                'at': to_iso8601(m.get('gmt_create'), fallback=created_iso),
                'direction': 'outgoing' if poster == 'seller' else 'incoming',
                'content': (m.get('content') or '').strip() or '(wiadomość)',
                'sender': m.get('sender_name') or buyer_name,
                'attachments': [],
            })
        if not messages:
            continue
        normalized.append({
            'inbox_id': inbox_id,
            'key': f'oms:aliexpress:aliexpress:{oid}',
            'contact_key': f'oms:aliexpress:aliexpress:contact:{buyer_key}',
            'contact_name': buyer_name,
            'closed': o.get('order_status') == 'FINISH',
            'unread': False,
            'source': 'aliexpress',
            'source_account': 'aliexpress',
            'id': oid,
            'subject': f'Zamówienie AliExpress #{oid}',
            'entities': [{'type': 'ALIEXPRESS_ORDER', 'id': oid, 'label': oid}],
            'messages': messages,
        })
    return normalized


def import_batches(account_id: int, threads: list, max_bytes: int = 15 * 1024 * 1024) -> dict:
    totals = {'threads_created': 0, 'messages_created': 0, 'messages_existing': 0, 'attachments_created': 0, 'threads': 0}
    if not threads:
        return totals
    compose_file = str(existing_root() / 'chatwoot' / 'compose.yaml')
    batches = []
    current = []
    current_size = 0
    for item in threads:
        encoded_len = len(json.dumps(item, ensure_ascii=False))
        if current and (current_size + encoded_len > max_bytes or len(current) >= 200):
            batches.append(current)
            current = []
            current_size = 0
        current.append(item)
        current_size += encoded_len
    if current:
        batches.append(current)

    for batch in batches:
        payload = json.dumps({'account_id': account_id, 'threads': batch}, ensure_ascii=False)
        proc = subprocess.run(
            ['docker', 'compose', '-f', compose_file, 'exec', '-T', 'rails',
             'bundle', 'exec', 'rails', 'runner', '/app/oms/marketplace_import.rb'],
            input=payload, capture_output=True, text=True, encoding='utf-8'
        )
        marker = [line.removeprefix('OMS_IMPORT_RESULT:') for line in proc.stdout.splitlines()
                  if line.startswith('OMS_IMPORT_RESULT:')]
        if proc.returncode != 0 or len(marker) != 1:
            err = (proc.stderr or proc.stdout or '').strip()[-800:]
            raise RuntimeError(f'Błąd importu do Chatwoot (kod {proc.returncode}): {err}')
        part = json.loads(marker[0])
        for k in totals:
            totals[k] += int(part.get(k, 0))
    return totals


def run_sync_cycle(days: int = 90, refresh_empik: bool = False, incremental: bool = False,
                   only_channels: set[str] | None = None) -> dict:
    SYNC_DIR.mkdir(parents=True, exist_ok=True)
    ATTACH_DIR.mkdir(parents=True, exist_ok=True)
    account_id, inbox_map = load_inbox_map()

    previous_state = {}
    if STATE_FILE.is_file():
        try:
            previous_state = json.loads(STATE_FILE.read_text(encoding='utf-8'))
        except ValueError:
            previous_state = {}

    cycle_started = datetime.now(timezone.utc)
    updated_since = (cycle_started - timedelta(days=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
    if incremental and previous_state.get('at'):
        try:
            prev_dt = datetime.fromisoformat(previous_state['at']) - timedelta(minutes=10)
            updated_since = prev_dt.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        except ValueError:
            pass

    report = {'at': cycle_started.isoformat(), 'incremental': incremental, 'channels': dict(previous_state.get('channels') or {})}

    def want(name: str) -> bool:
        return not only_channels or name in only_channels

    # 1. Empik
    if want('empik'):
        empik_gw = EmpikGateway()
        empik_cache = SYNC_DIR / 'empik-initial.json'
        if incremental:
            exp = empik_gw.read_all('M11', 'data', account='empik',
                                    query={'with_messages': True, 'updated_since': updated_since})
            empik_raw = json.loads(Path(exp['file']).read_text(encoding='utf-8'))['items']
        elif empik_cache.is_file() and not refresh_empik:
            empik_raw = json.loads(empik_cache.read_text(encoding='utf-8'))
        else:
            exp = empik_gw.read_all('M11', 'data', account='empik', query={'with_messages': True})
            empik_raw = json.loads(Path(exp['file']).read_text(encoding='utf-8'))['items']
            empik_cache.write_text(json.dumps(empik_raw, ensure_ascii=False), encoding='utf-8')
        empik_threads = build_mirakl_threads('empik', 'empik', inbox_map[('empik', 'empik')], empik_raw, empik_gw)
        empik_res = import_batches(account_id, empik_threads)
        report['channels']['empik'] = empik_res
        print(json.dumps({'channel': 'Empik', **empik_res}, ensure_ascii=False), flush=True)

    # 2. Media Expert
    if want('mediaexpert'):
        me_gw = MediaExpertGateway()
        me_cache = SYNC_DIR / 'mediaexpert-initial.json'
        if incremental:
            exp = me_gw.read_all('M11', 'data', account='mediaexpert',
                                 query={'with_messages': True, 'updated_since': updated_since})
            me_raw = json.loads(Path(exp['file']).read_text(encoding='utf-8'))['items']
        elif me_cache.is_file() and not refresh_empik:
            me_raw = json.loads(me_cache.read_text(encoding='utf-8'))
        else:
            exp = me_gw.read_all('M11', 'data', account='mediaexpert', query={'with_messages': True})
            me_raw = json.loads(Path(exp['file']).read_text(encoding='utf-8'))['items']
            me_cache.write_text(json.dumps(me_raw, ensure_ascii=False), encoding='utf-8')
        me_threads = build_mirakl_threads('mediaexpert', 'mediaexpert', inbox_map[('mediaexpert', 'mediaexpert')], me_raw, me_gw)
        me_res = import_batches(account_id, me_threads)
        report['channels']['mediaexpert'] = me_res
        print(json.dumps({'channel': 'Media Expert', **me_res}, ensure_ascii=False), flush=True)

    # 3. Allegro (3 accounts)
    if want('allegro'):
        allegro = Allegro(Vault())
        for alias in ALLEGRO_ACCOUNTS:
            raw_threads = fetch_allegro_account_threads(
                allegro, alias, days=days,
                include_older_unread=not incremental,
                since_iso=updated_since if incremental else None,
            )
            if not incremental:
                (SYNC_DIR / f'allegro-{alias}-initial.json').write_text(
                    json.dumps(raw_threads, ensure_ascii=False), encoding='utf-8'
                )
            built = build_allegro_threads(alias, inbox_map[('allegro', alias)], raw_threads, allegro)
            res = import_batches(account_id, built)
            report['channels'][f'allegro:{alias}'] = res
            print(json.dumps({'channel': f'Allegro · {alias}', **res}, ensure_ascii=False), flush=True)

    # 4. eMAG (RO, BG, HU — RMAs & Order observations)
    if want('emag'):
        emag_gw = EmagGateway()
        for mkt in EMAG_MARKETS:
            emag_threads = fetch_and_build_emag_threads(emag_gw, mkt, inbox_map[('emag', mkt)], incremental=incremental)
            res = import_batches(account_id, emag_threads)
            report['channels'][f'emag:{mkt}'] = res
            print(json.dumps({'channel': f'eMAG · {mkt.upper()}', **res}, ensure_ascii=False), flush=True)

    # 5. Erli (Buyer comments & Return notifications)
    if want('erli'):
        erli_gw = ErliGateway()
        erli_threads = fetch_and_build_erli_threads(erli_gw, inbox_map[('erli', 'erli')], incremental=incremental)
        erli_res = import_batches(account_id, erli_threads)
        report['channels']['erli'] = erli_res
        print(json.dumps({'channel': 'Erli', **erli_res}, ensure_ascii=False), flush=True)

    # 6. InPost · von Halsky (Returns, Claims & Order comments)
    if want('vonhalsky'):
        vh_gw = VonHalskyGateway()
        vh_threads = fetch_and_build_vonhalsky_threads(vh_gw, inbox_map[('vonhalsky', 'vonhalsky')])
        vh_res = import_batches(account_id, vh_threads)
        report['channels']['vonhalsky'] = vh_res
        print(json.dumps({'channel': 'InPost · von Halsky', **vh_res}, ensure_ascii=False), flush=True)

    # 7. AliExpress · Onoplus.pl (Buyer memos, Order messages & Disputes)
    if want('aliexpress'):
        ali_gw = AliExpressGateway()
        ali_threads = fetch_and_build_aliexpress_threads(ali_gw, inbox_map[('aliexpress', 'aliexpress')],
                                                         days=days, incremental=incremental)
        ali_res = import_batches(account_id, ali_threads)
        report['channels']['aliexpress'] = ali_res
        print(json.dumps({'channel': 'AliExpress · Onoplus.pl', **ali_res}, ensure_ascii=False), flush=True)

    STATE_FILE.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('SYNC_COMPLETE:', json.dumps(report, ensure_ascii=False), flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description='Synchronizuj wiadomości z marketplace do lokalnego Chatwoot.')
    parser.add_argument('--days', type=int, default=90, help='Zakres dni dla historii Allegro (domyślnie 90).')
    parser.add_argument('--refresh-empik', action='store_true', help='Pobierz Empik na nowo z API zamiast użyć cache początkowego.')
    parser.add_argument('--incremental', action='store_true', help='Pobierz tylko ostatnio zaktualizowane wątki.')
    parser.add_argument('--channels', default='', help='Lista kanałów po przecinku (np. emag,erli,vonhalsky,aliexpress).')
    parser.add_argument('--watch', action='store_true', help='Działaj w pętli na żywo, cyklicznie synchronizując zmiany.')
    parser.add_argument('--interval', type=int, default=90, help='Odstęp w sekundach dla trybu --watch (domyślnie 90s).')
    args = parser.parse_args()
    only = {c.strip().lower() for c in args.channels.split(',') if c.strip()} or None

    if not args.watch:
        run_sync_cycle(days=args.days, refresh_empik=args.refresh_empik, incremental=args.incremental, only_channels=only)
        return

    while True:
        try:
            run_sync_cycle(days=args.days, refresh_empik=False, incremental=True, only_channels=only)
        except Exception as exc:
            print(json.dumps({'sync_error': str(exc), 'at': datetime.now(timezone.utc).isoformat()},
                             ensure_ascii=False), flush=True)
        time.sleep(max(30, args.interval))


if __name__ == '__main__':
    main()
