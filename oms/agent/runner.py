"""Mandatory procedure loading, process scope, proposal validation and audit trail."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time
from uuid import uuid4

from oms.config import WORKSPACE
from .contracts import OUTPUTS, check_answer, parse_proposal, validate_input
from .memory import instructions, load_catalog, load_procedure


def make_context(procedure_id, payload, timeout=180, max_calls=3):
    procedure = load_procedure(procedure_id)
    validate_input(procedure_id, payload)
    directory = WORKSPACE / 'data/agent-tasks' / uuid4().hex
    directory.mkdir(parents=True)
    context = {'procedure_id': procedure_id, 'payload': payload,
               'procedure_version': procedure['version'], 'catalog_sha256': procedure['catalog_sha256'],
               'expires_at': time.time() + timeout, 'max_calls': max_calls}
    (directory / 'context.json').write_text(json.dumps(context, ensure_ascii=False, indent=2), encoding='utf-8')
    (directory / 'instructions.txt').write_text(instructions(procedure_id), encoding='utf-8')
    return directory, context


def prompt_for(procedure_id, payload, use_tool=False):
    request = {'procedure_id': procedure_id, 'payload': payload}
    if use_tool:
        action = ('Wywolaj dokladnie raz oms_read z name="oms_apply_procedure" i arguments rownymi '
                  + json.dumps(request, ensure_ascii=False, separators=(',', ':'))
                  + '. Nie zmieniaj payload, nie wykonuj innych narzedzi. '
                  'Po wyniku zwroc tylko zawartosc verified_result jako JSON.')
    else:
        goals = {
            'profit_net': 'Oblicz zysk po podanych kosztach netto. missing oznacza brakujace koszty, a nie brakujace klucze schematu.',
            'unique_offers': 'Usun duplikaty ID, policz unikalne oferty, braki stron i kompletnosc calego zadania.',
            'report_completeness': 'Podsumuj rzeczywista liczbe sprawdzonych opisow, bledow i trafien oraz ocen kompletnosc.',
            'variant_match': 'Porownaj wariant magazynowy source z oferta offer na podstawie cech i kodu EAN.',
            'description_extract': 'Dla kazdej oferty rozstrzygnij criterion, podaj decyzje yes/no/unknown i doslowny dowod z jej opisu.',
        }
        action = ('ZADANIE ' + procedure_id + ': ' + goals[procedure_id]
                  + ' Nie uzywaj narzedzi. WEJSCIE: ' + json.dumps(payload, ensure_ascii=False))
    return action + '\nSCHEMAT ODPOWIEDZI: ' + json.dumps(OUTPUTS[procedure_id], ensure_ascii=False, separators=(',', ':'))


def parse_opencode(log):
    events = []
    for line in log.splitlines():
        try:
            events.append(json.loads(line))
        except ValueError:
            continue
    texts = [event['part'].get('text', '') for event in events if event.get('type') == 'text']
    calls = [event['part'] for event in events if event.get('type') == 'tool_use']
    errors = [event.get('error') for event in events if event.get('type') == 'error']
    return '\n'.join(texts), calls, errors


def run_task(procedure_id, payload, engine='direct', credential=None, timeout=180):
    procedure = load_procedure(procedure_id)
    validate_input(procedure_id, payload)
    if engine == 'direct' and procedure_id == 'allegro_list':
        raise ValueError('Live API procedure requires engine=opencode')
    if engine == 'opencode' and procedure_id == 'description_extract':
        raise ValueError('Semantic extraction uses direct engine and requires Codex review')
    directory, context = make_context(procedure_id, payload, timeout)
    started = time.monotonic()
    calls, errors, normalizations, authoritative = [], [], [], None
    timed_out = False
    raw = ''
    if engine == 'direct':
        import urllib.request
        body = {'model': 'oms-qwen', 'temperature': 0, 'max_tokens': 512,
                'messages': [{'role': 'system', 'content': instructions(procedure_id)},
                             {'role': 'user', 'content': prompt_for(procedure_id, payload)}]}
        request = urllib.request.Request('https://home.tail6f0542.ts.net:18443/v1/chat/completions',
            data=json.dumps(body).encode('utf-8'), headers={'Content-Type': 'application/json',
                                                         'Authorization': 'Bearer ' + credential()})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                completion = json.load(response)
            (directory / 'model-response.json').write_text(json.dumps(completion, ensure_ascii=False), encoding='utf-8')
            raw = completion['choices'][0]['message'].get('content') or ''
            if completion['choices'][0].get('finish_reason') == 'length':
                errors.append('Model output was truncated')
        except Exception as error:
            errors.append('Model API failed: ' + type(error).__name__)
    elif engine == 'opencode':
        binary = Path(os.environ['LOCALAPPDATA']) / 'Programs/ai.opencode.desktop/resources/opencode-cli.exe'
        profile = 'oms-procedure-' + procedure_id
        command = [str(binary), '--standalone', 'run', '--format', 'json', '--model', 'oms/oms-qwen',
                   '--agent', profile, prompt_for(procedure_id, payload, use_tool=True)]
        environment = os.environ.copy()
        environment['OMS_QWEN_API_KEY'] = credential()
        environment.pop('OMS_ROUTER_API_KEY', None)
        environment['OMS_AGENT_TASK_FILE'] = str(directory / 'context.json')
        with (directory / 'opencode.jsonl').open('w', encoding='utf-8') as output:
            process = subprocess.Popen(command, cwd=WORKSPACE, env=environment, stdout=output, stderr=subprocess.DEVNULL)
            try:
                code = process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                code = process.wait(timeout=15)
        raw, calls, errors = parse_opencode((directory / 'opencode.jsonl').read_text(encoding='utf-8'))
        if any(call.get('tool') != 'oms_oms_read' for call in calls):
            errors.append('Unexpected tool attempted in scoped procedure')
        if any(call.get('state', {}).get('status') != 'completed' for call in calls):
            errors.append('A tool call failed or was rejected')
        if code != 0:
            errors.append('OpenCode process failed')
        trusted = directory / 'trusted-result.json'
        if trusted.exists():
            source = json.loads(trusted.read_text(encoding='utf-8'))
            if source.get('catalog_sha256') == context['catalog_sha256']:
                authoritative = source['verified_result']
        if authoritative is None:
            errors.append('Approved procedure was not executed; source result missing')
    else:
        raise ValueError('Unknown engine')
    parsed, parse_error = None, None
    try:
        parsed, normalizations = parse_proposal(raw)
        verdict = check_answer(procedure_id, payload, parsed, authoritative)
    except (ValueError, TypeError) as error:
        parse_error = str(error)[:200]
        verdict = check_answer(procedure_id, payload, None, authoritative)
        verdict['status'] = 'REJECTED'
        verdict['errors'].insert(0, parse_error)
    if errors or timed_out:
        verdict['status'] = 'REJECTED'
        verdict['errors'] += errors + (['Task deadline exceeded'] if timed_out else [])
    result = {'procedure': procedure, 'context': context, 'engine': engine, 'raw': raw, 'proposal': parsed,
              'normalizations': normalizations, 'calls': [{'tool': call.get('tool'), 'state': call.get('state')} for call in calls],
              'seconds': round(time.monotonic() - started, 3), 'timed_out': timed_out, **verdict}
    result['artifact'] = str(directory / 'result.json')
    if result['status'] != 'ACCEPTED':
        reviews = directory.parent.parent / 'agent-learning/review-requests'
        reviews.mkdir(parents=True, exist_ok=True)
        review = reviews / (directory.name + '.json')
        review.write_text(json.dumps({
            'status': 'pending_codex_review', 'task_artifact': result['artifact'],
            'procedure_id': procedure_id, 'procedure_version': procedure['version'],
            'catalog_sha256': procedure['catalog_sha256'], 'errors': result['errors'],
            'answer_status': result['status'], 'may_activate_knowledge': False,
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        result['review_request'] = str(review)
    (directory / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    return result


def sync_opencode_config():
    path = WORKSPACE / 'opencode.json'
    config = json.loads(path.read_text(encoding='utf-8-sig'))
    catalogue = load_catalog()
    agents = config.setdefault('agents', {})
    active = {identifier for identifier, procedure in catalogue['procedures'].items()
              if procedure.get('status') == 'approved' and identifier != 'description_extract'}
    for name in list(agents):
        if name.startswith('oms-procedure-') and name[len('oms-procedure-'):] not in active:
            del agents[name]
    for identifier in catalogue['procedures']:
        if identifier not in active:
            continue
        agents['oms-procedure-' + identifier] = {
            'mode': 'primary', 'model': 'oms/oms-qwen', 'system': instructions(identifier),
            'steps': 4, 'permissions': [
                {'action': '*', 'resource': '*', 'effect': 'deny'},
                {'action': 'oms_oms_read', 'resource': '*', 'effect': 'allow'},
            ]}
    base = agents['oms-worker']
    base['system'] = base['system'].split('\nAPPROVED GLOBAL RULES:')[0] + '\nAPPROVED GLOBAL RULES:\n' + '\n'.join(catalogue['global_rules'])
    path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main(argv=None, credential=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--procedure', required=True)
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--engine', choices=['direct', 'opencode'], default=None,
                        help='Default: approved MCP executor; semantic extraction uses direct with Codex review.')
    parser.add_argument('--timeout', type=int, default=180)
    args = parser.parse_args(argv)
    if not 5 <= args.timeout <= 600:
        parser.error('timeout must be 5..600 seconds')
    try:
        payload, _ = parse_proposal(args.input.read_text(encoding='utf-8-sig'))
        sync_opencode_config()
        engine = args.engine or ('direct' if args.procedure == 'description_extract' else 'opencode')
        result = run_task(args.procedure, payload, engine, credential, args.timeout)
    except Exception as error:
        print(json.dumps({'status':'REJECTED','errors':['Task failed before acceptance: '+type(error).__name__],
                          'proposal':None,'verified_result':None,'artifact':None}))
        return 2
    print(json.dumps({key: result[key] for key in ('status', 'proposal', 'verified_result', 'errors', 'artifact')}, ensure_ascii=False))
    return 0 if result['status'] == 'ACCEPTED' else 2
