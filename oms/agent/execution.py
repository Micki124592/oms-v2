"""Execute a bounded approved procedure inside the existing OMS process."""
import json
from pathlib import Path
import time

from jsonschema import Draft202012Validator

from oms.config import WORKSPACE
from .contracts import OUTPUTS, expected, validate_input
from .memory import load_procedure


def unwrap(value):
    if isinstance(value, tuple) and len(value) == 2:
        if value[1] is not None:
            return value[1]
        value = value[0]
    if isinstance(value, list) and len(value) == 1 and getattr(value[0], 'type', None) == 'text':
        return json.loads(value[0].text)
    return value


def load_scope(path):
    target = Path(path).resolve()
    task_root = (WORKSPACE / 'data/agent-tasks').resolve()
    if not target.is_relative_to(task_root) or target.name != 'context.json':
        raise ValueError('Task scope must be a connector-created context.json under data/agent-tasks')
    scope = json.loads(target.read_text(encoding='utf-8'))
    procedure = load_procedure(scope['procedure_id'])
    if scope.get('catalog_sha256') != procedure['catalog_sha256']:
        raise ValueError('Approved knowledge changed; restart the task with the new version')
    validate_input(scope['procedure_id'], scope['payload'])
    if time.time() > scope['expires_at']:
        raise ValueError('Task deadline exceeded')
    return scope, target


def check_scope(scope, procedure_id, payload):
    if load_procedure(scope['procedure_id'])['catalog_sha256'] != scope['catalog_sha256']:
        raise ValueError('Approved knowledge changed; restart scoped task')
    if time.time() > scope['expires_at']:
        raise ValueError('Task deadline exceeded')
    canonical = lambda value: json.dumps(value, sort_keys=True, ensure_ascii=False)
    if procedure_id != scope['procedure_id'] or canonical(payload) != canonical(scope['payload']):
        raise ValueError('Procedure/account/payload differs from the Codex task manifest')


async def execute(procedure_id, payload, backend_call=None):
    procedure = load_procedure(procedure_id)
    validate_input(procedure_id, payload)
    computed = expected(procedure_id, payload)
    if computed is not None:
        result = computed
    elif procedure_id == 'allegro_list':
        if backend_call is None:
            raise ValueError('This procedure requires an OMS backend')
        source = unwrap(await backend_call('allegro_offers', {
            'alias': payload['account'], 'limit': payload['limit'], 'offset': payload['offset']}))
        if not isinstance(source, dict) or not isinstance(source.get('offers'), list):
            raise ValueError('API did not return an offers list')
        offers = [{'id': str(offer['id']), 'name': offer['name']} for offer in source['offers']]
        if len({offer['id'] for offer in offers}) != len(offers):
            raise ValueError('API returned duplicate offer IDs')
        if len(offers) > payload['limit']:
            raise ValueError('API returned more offers than requested')
        total = source.get('totalCount')
        if total is not None and (isinstance(total, bool) or not isinstance(total, int) or total < 0):
            raise ValueError('Invalid totalCount from API')
        if offers and total is not None and payload['offset'] + len(offers) > total:
            raise ValueError('API totalCount conflicts with returned page')
        available = None if total is None else max(total - payload['offset'], 0)
        scope_complete = available is not None and len(offers) == min(payload['limit'], available)
        result = {'account': payload['account'], 'offers': offers, 'returned': len(offers),
                  'total_count': total, 'has_more': None if total is None else payload['offset'] + len(offers) < total,
                  'scope_complete': scope_complete,
                  'catalog_complete': scope_complete and payload['offset'] == 0 and len(offers) == total}
    else:
        raise ValueError('Semantic extraction has no deterministic executor; Codex must review it')
    Draft202012Validator(OUTPUTS[procedure_id]).validate(result)
    return {'procedure_id': procedure_id, 'procedure_version': procedure['version'],
            'catalog_sha256': procedure['catalog_sha256'], 'verified_result': result}
