"""Deterministic guards. Model proposals are never silently changed into successes."""
from decimal import Decimal, ROUND_HALF_UP
import json
import re
from typing import Any

from jsonschema import Draft202012Validator


def obj(properties, required=None):
    return {'type': 'object', 'properties': properties,
            'required': list(properties) if required is None else required, 'additionalProperties': False}


TEXT = {'type': 'string', 'minLength': 1}
COUNT = {'type': 'integer', 'minimum': 0}
NULL = {'type': 'null'}
BOOL = {'type': 'boolean'}
AMOUNT = {'anyOf': [{'type': 'string', 'pattern': r'^\d+(?:[.,]\d{1,2})?$'}, COUNT, NULL]}
STRINGS = {'type': 'array', 'items': TEXT, 'uniqueItems': True}
VARIANT = obj({'model': {'anyOf': [TEXT, NULL]}, 'color': {'anyOf': [TEXT, NULL]},
               'quantity': {'anyOf': [{'type': 'integer', 'minimum': 1}, NULL]}, 'ean': {'anyOf': [TEXT, NULL]}},
              ['model', 'color', 'quantity'])

INPUTS = {
    'profit_net': obj({'basis': {'const': 'net'}, 'currency': {'enum': ['PLN', 'EUR', 'RON', 'BGN', 'HUF', 'CZK']},
                       'revenue': AMOUNT, 'purchase_cost': AMOUNT, 'commission': AMOUNT, 'delivery': AMOUNT}),
    'unique_offers': obj({'expected_total': {'anyOf': [COUNT, NULL]}, 'expected_pages': COUNT,
                         'pages': {'type': 'array', 'items': obj({
        'page': COUNT, 'ids': {'type': 'array', 'items': TEXT}, 'error': {'anyOf': [TEXT, NULL]}})}}),
    'report_completeness': obj({'requested': COUNT, 'checked': COUNT, 'failed': COUNT, 'matches': COUNT}),
    'variant_match': obj({'source': VARIANT, 'offer': VARIANT}),
    'description_extract': obj({'criterion': TEXT, 'offers': {'type': 'array', 'minItems': 1,
                              'items': obj({'id': TEXT, 'description': {'type': 'string'}})}}),
    'allegro_list': obj({'account': TEXT, 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 5},
                         'offset': COUNT}),
}
OUTPUTS = {
    'profit_net': obj({'profit': {'anyOf': [{'type': 'string', 'pattern': r'^-?\d+\.\d{2}$'}, NULL]},
                       'missing': STRINGS}),
    'unique_offers': obj({'ids': STRINGS, 'unique': COUNT, 'missing': {'anyOf': [COUNT, NULL]},
                          'failed_pages': COUNT, 'missing_pages': COUNT, 'complete': BOOL}),
    'report_completeness': obj({'checked': COUNT, 'failed': COUNT, 'matches': COUNT, 'complete': BOOL}),
    'variant_match': obj({'match': {'anyOf': [BOOL, NULL]}, 'differences': STRINGS, 'missing': STRINGS}),
    'description_extract': obj({'items': {'type': 'array', 'items': obj({'id': TEXT,
        'decision': {'enum': ['yes', 'no', 'unknown']}, 'evidence': {'anyOf': [TEXT, NULL]}})}}),
    'allegro_list': obj({'account': TEXT, 'offers': {'type': 'array', 'items': obj({'id': TEXT, 'name': TEXT})},
                         'returned': COUNT, 'total_count': {'anyOf': [COUNT, NULL]},
                         'has_more': {'anyOf': [BOOL, NULL]}, 'scope_complete': BOOL, 'catalog_complete': BOOL}),
}


def validate_input(identifier, payload):
    Draft202012Validator(INPUTS[identifier]).validate(payload)
    if identifier == 'profit_net' and payload['revenue'] is None:
        raise ValueError('Known revenue is required')
    if identifier == 'report_completeness':
        if payload['matches'] > payload['checked'] or payload['checked'] + payload['failed'] > payload['requested']:
            raise ValueError('Inconsistent report counters')
    if identifier == 'unique_offers':
        pages = [page['page'] for page in payload['pages']]
        if len(pages) != len(set(pages)):
            raise ValueError('Duplicate page numbers do not prove complete retrieval')
        if any(page >= payload['expected_pages'] for page in pages):
            raise ValueError('Page outside requested range')
    if identifier == 'description_extract':
        ids = [item['id'] for item in payload['offers']]
        if len(ids) != len(set(ids)):
            raise ValueError('Duplicate source identifiers')
    return payload


def expected(identifier, payload):
    validate_input(identifier, payload)
    if identifier == 'profit_net':
        keys = ['purchase_cost', 'commission', 'delivery']
        missing = [key for key in keys if payload[key] is None]
        if missing:
            return {'profit': None, 'missing': missing}
        number = lambda value: Decimal(str(value).replace(',', '.'))
        amount = number(payload['revenue']) - sum((number(payload[key]) for key in keys), Decimal(0))
        return {'profit': str(amount.quantize(Decimal('.01'), rounding=ROUND_HALF_UP)), 'missing': []}
    if identifier == 'unique_offers':
        ids = sorted({identifier for page in payload['pages'] if page['error'] is None for identifier in page['ids']})
        failed = sum(page['error'] is not None for page in payload['pages'])
        missing_pages = payload['expected_pages'] - len(payload['pages'])
        total = payload['expected_total']
        return {'ids': ids, 'unique': len(ids), 'missing': None if total is None else max(total-len(ids), 0),
                'failed_pages': failed, 'missing_pages': missing_pages,
                'complete': total is not None and len(ids) == total and failed == 0 and missing_pages == 0}
    if identifier == 'report_completeness':
        return {key: payload[key] for key in ('checked', 'failed', 'matches')} | {
            'complete': payload['checked'] == payload['requested'] and payload['failed'] == 0}
    if identifier == 'variant_match':
        differences, missing = [], []
        for key in ('model', 'color', 'quantity'):
            left, right = payload['source'][key], payload['offer'][key]
            if left is None or right is None:
                missing.append(key)
            elif left != right:
                differences.append(key)
        left_ean, right_ean = payload['source'].get('ean'), payload['offer'].get('ean')
        ean_conflict = left_ean is not None and right_ean is not None and left_ean != right_ean
        match = False if differences else None if missing or ean_conflict else True
        if ean_conflict:
            differences.append('ean')
        return {'match': match,
                'differences': differences, 'missing': missing}
    return None  # Semantic extraction and live API need external evidence.


def parse_proposal(text):
    normalized = []
    value = text.strip()
    fenced = re.fullmatch(r'```(?:json)?\s*\n?(.*?)\n?```', value, flags=re.S)
    if fenced:
        value = fenced.group(1).strip()
        normalized.append('removed_whole_json_fence')

    def pairs(items):
        result = {}
        for key, item in items:
            if key in result:
                raise ValueError('Duplicate JSON key: ' + key)
            result[key] = item
        return result

    def invalid_constant(value):
        raise ValueError('Non-finite JSON number')

    return json.loads(value, object_pairs_hook=pairs, parse_constant=invalid_constant), normalized


def check_answer(identifier, payload, proposal: Any, authoritative=None):
    validate_input(identifier, payload)
    errors = [error.message for error in Draft202012Validator(OUTPUTS[identifier]).iter_errors(proposal)]
    computed = expected(identifier, payload)
    truth = authoritative if authoritative is not None else computed
    if truth is not None and proposal != truth:
        errors.append('Answer differs from deterministic/source result')
    if identifier == 'description_extract' and not errors:
        sources = {item['id']: item['description'] for item in payload['offers']}
        ids = [item['id'] for item in proposal['items']]
        if len(ids) != len(set(ids)) or set(ids) != set(sources):
            errors.append('Each source ID must appear exactly once; invented IDs are forbidden')
        for item in proposal['items']:
            quote = item['evidence']
            if quote is not None and (item['id'] not in sources or quote not in sources[item['id']]):
                errors.append('Evidence must be a verbatim fragment of the same source')
            if item['decision'] != 'unknown' and quote is None:
                errors.append('A yes/no decision requires source evidence')
            if item['decision'] == 'unknown' and quote is not None:
                errors.append('Unknown classification uses evidence=null; do not imply proof')
    level = 'deterministic' if computed is not None else 'source_verified' if authoritative is not None else 'evidence_only'
    return {'status': 'REJECTED' if errors else 'NEEDS_REVIEW' if level == 'evidence_only' else 'ACCEPTED',
            'errors': errors, 'verification_level': level, 'verified_result': truth}
