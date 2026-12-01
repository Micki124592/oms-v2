"""Local outbox worker. Stdio bridge to Chatwoot, credentials stay in WinVault.

New UI replies only. Does not send historical local messages, retry uncertain
writes, infer financial instructions, or bypass unavailable marketplace APIs.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from oms.config import existing_data, existing_root

from filelock import FileLock, Timeout
from chatwoot.outbound import Sender, LocalReject, Rejected, Uncertain

DATA = existing_data('chatwoot-outbound')
COMPOSE = existing_root() / 'chatwoot' / 'compose.yaml'


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    with temp.open('w', encoding='utf-8') as output:
        json.dump(data, output, ensure_ascii=False, indent=2)
        output.flush()
        os.fsync(output.fileno())
    temp.replace(path)


def bridge(action, **kwargs):
    result = subprocess.run(['docker', 'compose', '-f', str(COMPOSE), 'exec', '-T', 'rails',
                             'bundle', 'exec', 'rails', 'runner', '/app/oms/outbound_bridge.rb'],
                            input=json.dumps({'account_id': 1, 'action': action, **kwargs}, ensure_ascii=False),
                            capture_output=True, encoding='utf-8', timeout=180)
    markers = [line.removeprefix('OMS_OUTBOUND_RESULT:') for line in result.stdout.splitlines()
               if line.startswith('OMS_OUTBOUND_RESULT:')]
    if result.returncode or len(markers) != 1:
        # Runner may include submitted content/filenames in errors. Keep it local.
        raise RuntimeError('Nie udało się odczytać/zapisać stanu odpowiedzi w Chatwoot. Nic nie jest automatycznie ponawiane.')
    return json.loads(markers[0])


def mapping():
    data = json.loads((existing_data('chatwoot_marketplaces.json')).read_text(encoding='utf-8'))
    return {(row['marketplace'], row['account']): row['inbox_id'] for row in data['inboxes']}


def process(job, sender, call_bridge=bridge, journal_dir=None):
    """Crash-safe single attempt. A durable receipt precedes local ACK."""
    journal_dir = journal_dir or DATA / 'receipts'
    receipt = journal_dir / f"{int(job['id'])}-{job['claim_token']}.json"
    identity = {'message_id': job['id'], 'claim_token': job['claim_token']}
    attempted = False
    try:
        prepared = sender.prepare(job)  # GET only and local validation
    except Exception as error:
        detail = str(error) if isinstance(error, LocalReject) else 'Nie udało się sprawdzić odbiorcy i przygotować wiadomości. Nic nie wysłano.'
        result = {**identity, 'outcome': 'failed', 'error': detail}
    else:
        try:
            approval = call_bridge('attempt', **identity)
            if not approval.get('allowed'):
                raise RuntimeError('Attempt denied')
            attempted = True
            result = {**identity, 'outcome': 'accepted', **sender.send(prepared)}
        except Rejected as error:
            result = {**identity, 'outcome': 'failed', 'error': str(error)}
        except Exception as error:
            if attempted:
                detail = str(error) if isinstance(error, Uncertain) else 'Wynik wysyłki jest niepewny. Sprawdź panel marketplace; nie ponowiono wysyłki.'
                result = {**identity, 'outcome': 'uncertain', 'error': detail}
            else:
                # No network write was made; attempt might already be marked in
                # DB if the bridge died returning its result. Still never retry.
                result = {**identity, 'outcome': 'failed', 'error': 'Zmieniła się wiadomość, konfiguracja lub stan kolejki. Nic nie wysłano; przygotuj nową odpowiedź.'}
    save_json(receipt, result)
    call_bridge('settle', **result)
    receipt.rename(receipt.with_suffix('.done.json'))
    return result['outcome']


def recover_receipts(call_bridge=bridge):
    for receipt in sorted((DATA / 'receipts').glob('*.json')):
        if receipt.name.endswith('.done.json'):
            continue
        value = json.loads(receipt.read_text(encoding='utf-8'))
        call_bridge('settle', **value)
        receipt.rename(receipt.with_suffix('.done.json'))


def cycle(sender):
    recover_receipts()
    bridge('recover')
    claimed = bridge('claim')['jobs']
    outcomes = []
    for job in claimed:
        outcomes.append(process(job, sender))
    status = bridge('status')
    save_json(DATA / 'status.json', {'at_epoch': time.time(), 'last_cycle': outcomes, **status})
    print(json.dumps({'at_epoch': time.time(), 'processed': len(outcomes), 'outcomes': outcomes,
                      'enabled': status['config'].get('enabled', False)}, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--watch', action='store_true')
    parser.add_argument('--interval', type=int, default=15)
    parser.add_argument('--enable', action='store_true', help='Włącz wysyłkę wyłącznie nowych odpowiedzi od tej chwili.')
    parser.add_argument('--disable', action='store_true')
    parser.add_argument('--status', action='store_true')
    args = parser.parse_args()
    if args.enable and args.disable:
        parser.error('Wybierz enable albo disable.')
    DATA.mkdir(parents=True, exist_ok=True)
    if args.status:
        print(json.dumps(bridge('status'), ensure_ascii=False, indent=2))
        return
    if args.enable or args.disable:
        result = bridge('configure', enabled=args.enable,
                        inboxes={f'{source}:{account}': inbox for (source, account), inbox in mapping().items()})
        print(json.dumps(result, ensure_ascii=False), flush=True)
        if not args.watch:
            return
    with FileLock(str(DATA / 'worker.lock'), timeout=0):
        sender = Sender(mapping())
        while True:
            try:
                cycle(sender)
            except Exception as error:
                print(json.dumps({'at_epoch': time.time(), 'error': str(error)}, ensure_ascii=False), flush=True)
                if not args.watch:
                    raise SystemExit(1) from None
            if not args.watch:
                break
            time.sleep(max(10, args.interval))


if __name__ == '__main__':
    try:
        main()
    except Timeout:
        raise SystemExit('Moduł odpowiedzi już działa. Nie uruchomiono drugiej instancji.') from None
