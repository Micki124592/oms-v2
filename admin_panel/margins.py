"""Exact-SKU purchase import and the local marginboard data store.

The supplied workbook owns BOTH prices. Never derive one from the other and
never fill a missing current price with a historic price from the old board.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
from oms.config import existing_data
import posixpath
import shutil
import xml.etree.ElementTree as ET
from zipfile import ZipFile

NS = {'s': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'
ROOT = Path(__file__).resolve().parents[1]


def amount(value):
    try:
        n = Decimal(str(value).replace(',', '.').strip())
        return n if n.is_finite() and n >= 0 else None
    except (ValueError, InvalidOperation):
        return None


def read_prices(path):
    prices, conflicts, invalid, seen = {}, set(), [], {}
    count = 0
    with ZipFile(path) as archive:
        strings = []
        if 'xl/sharedStrings.xml' in archive.namelist():
            strings = [''.join(t.text or '' for t in si.findall('.//s:t', NS))
                       for si in ET.fromstring(archive.read('xl/sharedStrings.xml')).findall('s:si', NS)]
        workbook = ET.fromstring(archive.read('xl/workbook.xml'))
        sheets = workbook.findall('s:sheets/s:sheet', NS)
        links = {r.get('Id'): r.get('Target') for r in ET.fromstring(archive.read('xl/_rels/workbook.xml.rels'))}
        matched = []
        for sheet in sheets:
            target = links[sheet.get(REL)]
            name = target.lstrip('/') if target.startswith('/') else posixpath.normpath('xl/' + target)
            rows = ET.fromstring(archive.read(name)).findall('s:sheetData/s:row', NS)
            def values(row):
                result = {}
                for cell in row.findall('s:c', NS):
                    column = ''.join(c for c in cell.get('r', '') if c.isalpha())
                    kind = cell.get('t')
                    value = cell.findtext('s:v', default='', namespaces=NS)
                    if kind == 's':
                        value = strings[int(value)] if value else ''
                    elif kind == 'inlineStr':
                        value = ''.join(t.text or '' for t in cell.findall('.//s:t', NS))
                    elif kind in ('e', 'b'):
                        value = ''
                    result[column] = value
                return result
            for index, row in enumerate(rows[:20]):
                header = {str(v).strip().casefold(): k for k, v in values(row).items()}
                if all(k in header for k in ('symbol', 'cena netto', 'cena brutto')):
                    matched.append((sheet.get('name'), rows[index + 1:], header, values))
                    break
        if len(matched) != 1:
            raise ValueError('Plik musi zawierać jeden arkusz z kolumnami Symbol, Cena netto i Cena brutto.')
        sheet_name, rows, header, values = matched[0]
        for row in rows:
            cells = values(row)
            sku = str(cells.get(header['symbol'], '')).strip()
            if not sku:
                continue
            count += 1
            net, gross = amount(cells.get(header['cena netto'])), amount(cells.get(header['cena brutto']))
            if net is None or gross is None or gross < net or (net == 0 and gross != 0):
                invalid.append({'row': row.get('r'), 'sku': sku})
                conflicts.add(sku)
                continue
            pair = (net, gross)
            if sku in seen and seen[sku] != pair:
                conflicts.add(sku)
            seen[sku] = pair
            prices[sku] = {'net': str(net), 'gross': str(gross), 'row': int(row.get('r'))}
        for sku in conflicts:
            prices.pop(sku, None)
    return prices, {'sheet': sheet_name, 'rows': count, 'uniqueSkus': len(prices),
                    'conflictingSkus': sorted(conflicts), 'invalidRows': invalid}


def inferred_rate(price):
    net, gross = amount(price['net']), amount(price['gross'])
    if net == 0:
        return None
    matches = [rate for rate in (0, 5, 8, 23)
               if abs(net * (1 + Decimal(rate) / 100) - gross) <= Decimal('.015')]
    # Cent rounding makes small amounts ambiguous. Base prices remain exact;
    # do not advertise a guessed VAT rate for manual overrides.
    return str(matches[0]) if len(matches) == 1 else None


def sum_complete(items, field):
    values = [amount(c.get(field)) for c in items]
    return str(sum(values)) if values and all(v is not None for v in values) else None


def update_components(items, prices):
    for item in items:
        price = prices.get(str(item.get('sku') or '').strip())
        nested = item.get('components') or []
        if nested:
            update_components(nested, prices)
        if price:
            unit_net, unit_gross = price['net'], price['gross']
            item['vat_rate'] = inferred_rate(price)
            item['purchase_source_row'] = price['row']
            item['status'] = 'dopasowano_sku'
        elif nested:
            unit_net = sum_complete(nested, 'line_net_pln')
            unit_gross = sum_complete(nested, 'line_gross_pln')
            item['vat_rate'] = None
            item['status'] = 'wyliczono_skladniki' if unit_net is not None and unit_gross is not None else 'brak_cen_skladnikow'
        else:
            unit_net = unit_gross = None
            item['vat_rate'] = None
            item['status'] = 'brak_ceny_sku'
        item['unit_net_pln'], item['unit_gross_pln'] = unit_net, unit_gross
        quantity = amount(item.get('quantity'))
        for basis, unit in (('net', unit_net), ('gross', unit_gross)):
            item[f'line_{basis}_pln'] = str(quantity * Decimal(unit)) if quantity is not None and quantity > 0 and unit is not None else None
        if quantity is None or quantity <= 0:
            item['status'] = 'nieprawidlowa_ilosc'


def merge_prices(source, prices):
    data = deepcopy(source)
    for row in data['offers']:
        if row.get('status') != 'active':
            raise ValueError('Dane wejściowe zawierają oferty inne niż active.')
        bundle = row.get('purchase_bundle')
        if bundle:
            items = bundle['components']
            update_components(items, prices)
            for basis in ('net', 'gross'):
                bundle[f'total_{basis}_pln'] = sum_complete(items, f'line_{basis}_pln')
                bundle[f'known_subtotal_{basis}_pln'] = str(sum(amount(c.get(f'line_{basis}_pln')) or Decimal(0) for c in items))
            bundle['missing_count'] = sum(c.get('line_net_pln') is None or c.get('line_gross_pln') is None for c in items)
            bundle['status'] = 'wyliczono_skladniki' if items and not bundle['missing_count'] else 'brak_cen_skladnikow' if items else 'brak_skladu_zestawu'
        price = prices.get(str(row.get('sku') or '').strip())
        if price:
            row.update(purchase_price_net_pln=price['net'], purchase_price_gross_pln=price['gross'],
                       purchase_cost_method='sku', purchase_match_status='dopasowano_sku',
                       purchase_vat_rate=inferred_rate(price), purchase_source_row=price['row'])
        elif bundle and bundle.get('total_net_pln') is not None and bundle.get('total_gross_pln') is not None:
            row.update(purchase_price_net_pln=bundle['total_net_pln'], purchase_price_gross_pln=bundle['total_gross_pln'],
                       purchase_cost_method='bundle_components', purchase_match_status='wyliczono_skladniki', purchase_vat_rate=None)
        else:
            row.update(purchase_price_net_pln=None, purchase_price_gross_pln=None, purchase_cost_method=None,
                       purchase_match_status=bundle['status'] if bundle else 'brak_w_cenniku', purchase_vat_rate=None)
        row.pop('purchase_legacy_net_pln', None)
    return data


def import_prices(workbook: Path, offers: Path, directory: Path):
    source_bytes, workbook_bytes = offers.read_bytes(), workbook.read_bytes()
    source = json.loads(source_bytes)
    prices, report = read_prices(workbook)
    data = merge_prices(source, prices)
    digest = hashlib.sha256(workbook_bytes).hexdigest()
    timestamp = datetime.now(timezone.utc).isoformat()
    report.update(filename=workbook.name, sha256=digest, importedAt=timestamp,
                  offers=len(data['offers']), direct=sum(r['purchase_cost_method'] == 'sku' for r in data['offers']),
                  bundles=sum(r['purchase_cost_method'] == 'bundle_components' for r in data['offers']),
                  missing=sum(r['purchase_price_net_pln'] is None for r in data['offers']))
    data.update(purchase_basis='nexo-explicit-pair-v1', purchase_revision=digest,
                purchase_source='Subiekt nexo · netto i brutto z osobnych kolumn · dopasowanie po SKU',
                purchase_file_modified=datetime.fromtimestamp(workbook.stat().st_mtime, timezone.utc).isoformat(), purchase_import=report)
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / 'sources'
    archive.mkdir(exist_ok=True)
    (archive / f'{digest}.xlsx').write_bytes(workbook_bytes)
    (archive / 'offers_original.json').write_bytes(source_bytes)
    temporary = directory / 'current.tmp'
    temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    temporary.replace(directory / 'current.json')
    (directory / 'import-report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    assert hashlib.sha256(workbook.read_bytes()).hexdigest() == digest
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--workbook', required=True, type=Path)
    parser.add_argument('--offers', required=True, type=Path)
    args = parser.parse_args()
    report = import_prices(args.workbook, args.offers, existing_data('admin-panel', 'margins'))
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
