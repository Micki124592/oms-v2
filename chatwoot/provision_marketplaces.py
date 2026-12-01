"""Provision the explicitly requested local marketplace inboxes and saved views.

Run from OMS: .venv-allegro/Scripts/python.exe chatwoot/provision_marketplaces.py
No marketplace API calls, contacts, conversations, webhooks or messages are created.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from oms.config import existing_data, existing_root

import httpx
from oms.integrations.chatwoot.client import Chatwoot


CHANNELS = [
    ('allegro', 'onoplus_pl', 'Allegro · onoplus_pl'),
    ('allegro', 'dana24online', 'Allegro · dana24online'),
    ('allegro', 'Direct2You', 'Allegro · Direct2You'),
    ('empik', 'empik', 'Empik'),
    ('aliexpress', 'aliexpress', 'AliExpress · Onoplus.pl'),
    ('emag', 'ro', 'eMAG · Rumunia'),
    ('emag', 'bg', 'eMAG · Bułgaria'),
    ('emag', 'hu', 'eMAG · Węgry'),
    ('erli', 'erli', 'Erli'),
    ('mediaexpert', 'mediaexpert', 'Media Expert'),
    ('vonhalsky', 'vonhalsky', 'InPost · von Halsky'),
]


def condition(key, values=None, operator='equal_to'):
    return {'attribute_key': key, 'filter_operator': operator,
            'values': values or [], 'query_operator': None}


def queries(inbox_id):
    inbox = condition('inbox_id', [inbox_id])
    active = condition('status', ['open', 'pending', 'snoozed'])
    groups = {
        'Nowe': [inbox, active, condition('assignee_id', operator='is_not_present')],
        'W trakcie': [inbox, active, condition('assignee_id', operator='is_present')],
        'Zakończone': [inbox, condition('status', ['resolved'])],
        'Nieodczytane': [inbox],
    }
    result = {}
    for name, conditions in groups.items():
        conditions = [dict(c, query_operator='AND' if i < len(conditions)-1 else None)
                      for i, c in enumerate(conditions)]
        result[name] = {'payload': conditions}
        if name == 'Nieodczytane':
            result[name]['oms_unread_only'] = True
    return result


def main():
    config = Chatwoot().config()
    report = []
    with httpx.Client(base_url=config['base_url'], headers={'api_access_token': config['api_token']},
                      timeout=30, follow_redirects=False, trust_env=False) as client:
        base = f"/api/v1/accounts/{config['account_id']}"

        def request(method, path, body=None):
            response = client.request(method, base + path, json=body)
            if not response.is_success:
                raise RuntimeError(f'{method} {path}: HTTP {response.status_code}; nie ponawiaj zapisu bez odczytu stanu.')
            return response.json() if response.content else None

        profile = client.get('/api/v1/profile')
        profile.raise_for_status()
        user_id = profile.json()['id']
        inboxes = request('GET', '/inboxes')['payload']
        folders = request('GET', '/custom_filters?filter_type=conversation')
        for marketplace, account, name in CHANNELS:
            matches = [i for i in inboxes if i['name'] == name]
            if len(matches) > 1:
                raise RuntimeError('Powielona skrzynka: ' + name)
            if matches:
                inbox = matches[0]
                if inbox['channel_type'] != 'Channel::Api':
                    raise RuntimeError('Istniejąca skrzynka ma inny typ: ' + name)
            else:
                inbox = request('POST', '/inboxes', {
                    'name': name, 'channel': {'type': 'api'}, 'enable_auto_assignment': False,
                    'greeting_enabled': False, 'csat_survey_enabled': False,
                    'timezone': 'Europe/Warsaw',
                })
                inboxes.append(inbox)
            inbox_id = inbox['id']
            members = request('GET', f'/inbox_members/{inbox_id}')
            if user_id not in [m['id'] for m in members['payload']]:
                request('POST', '/inbox_members', {'inbox_id': inbox_id, 'user_ids': [user_id]})
            saved = []
            for stage, query in queries(inbox_id).items():
                title = f'{name} — {stage}'
                existing = [f for f in folders if f['name'] == title]
                if len(existing) > 1:
                    raise RuntimeError('Powielony folder: ' + title)
                if existing:
                    folder = existing[0]
                    if folder['query'] != query:
                        raise RuntimeError('Istniejący folder ma inne warunki: ' + title)
                else:
                    folder = request('POST', '/custom_filters', {'custom_filter': {
                        'name': title, 'filter_type': 'conversation', 'query': query}})
                    folders.append(folder)
                # Validate the exact saved query against the live filtering endpoint.
                result = request('POST', '/conversations/filter', folder['query'])
                if 'payload' not in result:
                    raise RuntimeError('Nieprawidłowa odpowiedź folderu: ' + title)
                saved.append({'id': folder['id'], 'name': title})
            report.append({'marketplace': marketplace, 'account': account,
                           'inbox_id': inbox_id, 'name': name, 'folders': saved})
            print(json.dumps({'inbox': name, 'id': inbox_id, 'verified_folders': len(saved)}, ensure_ascii=False), flush=True)
    path = existing_data('chatwoot_marketplaces.json')
    path.write_text(json.dumps({'account_id': config['account_id'], 'owner_user_id': user_id,
                                'inboxes': report}, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'OK: {len(report)} skrzynek, {sum(len(r["folders"]) for r in report)} folderów.')


if __name__ == '__main__':
    main()
