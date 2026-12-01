"""Explicit read-only integration check; invokes a real model and Allegro API."""
import json
import os
from pathlib import Path
import subprocess
import sys

from client import read_key

ROOT = Path(__file__).resolve().parents[2]


def main():
    prompt = (
        'Test tylko odczytu. Najpierw oms_schema dla allegro_offers. '
        'Potem oms_read: name allegro_offers, arguments alias dana24online, '
        'limit liczba 1, offset liczba 0. Nie wykonuj zadnych zmian. '
        'Jesli summary.offers.items wynosi 1, masz juz potwierdzenie i nie pobieraj '
        'kolejnych fragmentow. Na koniec odpowiedz jednym zdaniem. Nie podawaj danych klientow.'
    )
    binary = Path(os.environ['LOCALAPPDATA']) / 'Programs/ai.opencode.desktop/resources/opencode-cli.exe'
    command = [str(binary), '--standalone', 'run', '--format', 'json',
               '--model', 'oms/oms-qwen', '--agent', 'oms-worker', prompt]
    environment = os.environ.copy()
    environment['OMS_QWEN_API_KEY'] = read_key('qwen')
    environment.pop('OMS_ROUTER_API_KEY', None)
    directory = ROOT / 'data/local-model-client'
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'opencode-mcp-test.jsonl').open('w', encoding='utf-8') as output:
        result = subprocess.run(command, cwd=ROOT, stdout=output, stderr=subprocess.PIPE,
                                encoding='utf-8', errors='replace', timeout=240, env=environment)
    events = []
    for line in (directory / 'opencode-mcp-test.jsonl').read_text(encoding='utf-8').splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            pass
    tools = [event['part'] for event in events if event.get('type') == 'tool_use']
    calls = [{'tool': item.get('tool'), 'status': item.get('state', {}).get('status'),
              'input': item.get('state', {}).get('input')} for item in tools]
    reads = [item for item in tools if item.get('state', {}).get('input', {}).get('name') == 'allegro_offers'
             and item.get('tool') == 'oms_oms_read']
    api_ok = False
    for item in reads:
        state = item.get('state', {})
        try:
            value = json.loads(state.get('output', '{}'))
            if isinstance(value, dict) and value.get('result_id'):
                value = json.loads((ROOT / 'data/agent-results' / (value['result_id'] + '.json')).read_text(encoding='utf-8'))
            arguments = state.get('input', {}).get('arguments', {})
            api_ok = (state.get('status') == 'completed' and isinstance(value, dict)
                      and isinstance(value.get('offers'), list) and len(value['offers']) == 1
                      and arguments.get('alias') == 'dana24online' and arguments.get('limit') == 1)
        except (ValueError, OSError):
            pass
    report = {'exit_code': result.returncode, 'calls': calls, 'api_offers_response': api_ok,
              'errors': [event.get('error') for event in events if event.get('type') == 'error'],
              'final': [event['part'].get('text', '') for event in events if event.get('type') == 'text']}
    (directory / 'opencode-mcp-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))
    return int(result.returncode != 0 or not api_ok or not report['final'] or report['errors'])


if __name__ == '__main__':
    sys.exit(main())
