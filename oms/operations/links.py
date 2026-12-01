"""Conservative offline validation of explicit offer-to-product links."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from typing import Any
from uuid import uuid4

from oms.config import WORKSPACE


def text(value):
    if not isinstance(value, str) or not value.strip():
        return None
    return ' '.join(value.split()).casefold()


def identity(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{field}: wymagany niepusty tekst; kody i ID zapisuj jako tekst.')
    return value.strip()


def quantity(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


def composition(value):
    if not isinstance(value, list) or not value:
        return None
    result = Counter()
    for item in value:
        if not isinstance(item, dict) or not isinstance(item.get('sku'), str) or not item['sku'].strip() or quantity(item.get('quantity')) is None:
            return None
        # Component identifiers refer to one explicitly stated Sellasist panel.
        result[item['sku'].strip()] += item['quantity']
    return dict(result)


def compare(offer, product):
    differences, missing = [], []
    for field in ('model', 'variant', 'kind', 'quantity'):
        normalizer = quantity if field == 'quantity' else text
        a, b = normalizer(offer.get(field)), normalizer(product.get(field))
        if a is None or b is None:
            missing.append(field)
        elif a != b:
            differences.append(field)
    for field in ('sku', 'ean'):
        a, b = offer.get(field), product.get(field)
        if isinstance(a, str) and isinstance(b, str) and a.strip() and b.strip() and a.strip() != b.strip():
            differences.append(field)
    kinds = {text(offer.get('kind')), text(product.get('kind'))}
    if not kinds <= {'single', 'set'}:
        missing.append('kind(single/set)')
    if 'set' in kinds:
        a, b = composition(offer.get('components')), composition(product.get('components'))
        if a is None or b is None:
            missing.append('components')
        elif a != b:
            differences.append('components')
    return differences, missing


def audit_links(offers: list[dict[str, Any]], products: list[dict[str, Any]]) -> dict:
    if not isinstance(offers, list) or not isinstance(products, list):
        raise ValueError('offers i products muszą być listami.')
    index = defaultdict(list)
    for product in products:
        if not isinstance(product, dict):
            raise ValueError('Produkt musi być obiektem JSON.')
        key = (identity(product.get('panel'), 'product.panel'), identity(product.get('id'), 'product.id'))
        index[key].append(product)
    rows, seen = [], set()
    for offer in offers:
        if not isinstance(offer, dict):
            raise ValueError('Oferta musi być obiektem JSON.')
        key = tuple(identity(offer.get(field), 'offer.' + field) for field in ('channel', 'account', 'id', 'panel'))
        market = offer.get('market', '')
        if not isinstance(market, str) or (key[0] == 'emag' and market not in {'ro', 'bg', 'hu'}):
            raise ValueError('eMAG wymaga jawnego market: ro, bg albo hu.')
        offer_key = (key[0], key[1], market, key[2])
        if offer_key in seen:
            raise ValueError('Powtórzona oferta w tym samym kanale, koncie i rynku.')
        seen.add(offer_key)
        row = {'channel': key[0], 'account': key[1], 'market': market, 'offer_id': key[2], 'panel': key[3]}
        target = offer.get('product_id')
        if target is None or target == '':
            row['status'] = 'missing_link'
            rows.append(row)
            continue
        target = identity(target, 'offer.product_id')
        row['product_id'] = target
        matches = index.get((key[3], target), [])
        if not matches:
            row['status'] = 'target_missing'
        elif len(matches) > 1:
            row['status'] = 'ambiguous_target'
        else:
            differences, missing = compare(offer, matches[0])
            row.update(status='mismatch' if differences else ('needs_review' if missing else 'confirmed'),
                       differences=differences, missing=missing)
        rows.append(row)
    return {'generated_at': datetime.now(timezone.utc).isoformat(), 'summary': dict(Counter(row['status'] for row in rows)),
            'offers_count': len(offers), 'products_count': len(products), 'rows': rows}


def audit_to_report(offers: list[dict[str, Any]], products: list[dict[str, Any]]) -> dict:
    result = audit_links(offers, products)
    folder = WORKSPACE / 'data' / 'reports' / 'links'
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (uuid4().hex + '.json')
    with path.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
    return {'summary': result['summary'], 'offers_count': len(offers), 'report': str(path), 'sample': result['rows'][:20]}
