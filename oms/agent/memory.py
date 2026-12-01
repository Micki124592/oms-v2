"""Load only host-approved knowledge. The model has no promotion endpoint."""
import hashlib
import json
from pathlib import Path

CATALOG = Path(__file__).with_name('catalog.json')


def load_catalog():
    data = json.loads(CATALOG.read_text(encoding='utf-8'))
    if data.get('status') != 'approved' or data.get('approved_by') != 'Codex':
        raise ValueError('Knowledge catalogue is not approved by Codex')
    return data


def load_procedure(identifier):
    catalogue = load_catalog()
    procedure = catalogue['procedures'].get(identifier)
    if procedure is None or procedure.get('status') != 'approved':
        raise ValueError('Unknown or unapproved procedure: ' + identifier)
    return dict(procedure, id=identifier, catalog_version=catalogue['version'],
                catalog_sha256=hashlib.sha256(CATALOG.read_bytes()).hexdigest())


def instructions(identifier):
    catalogue = load_catalog()
    procedure = load_procedure(identifier)
    return ('ZATWIERDZONA PROCEDURA ' + identifier + ' v' + procedure['version'] + '\n'
            + '\n'.join('- ' + rule for rule in catalogue['global_rules'] + procedure['rules']))
