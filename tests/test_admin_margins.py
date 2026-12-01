from copy import deepcopy
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from zipfile import ZipFile

from admin_panel.margins import read_prices, merge_prices, import_prices


def workbook(path, records):
    from xml.sax.saxutils import escape
    rows = [['Symbol', 'Nazwa', 'Cena netto', 'Cena brutto'], *records]
    xml = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
    for i, row in enumerate(rows, 1):
        xml += f'<row r="{i}">'
        for j, v in enumerate(row):
            xml += f'<c r="{chr(65+j)}{i}" t="inlineStr"><is><t>{escape(str(v))}</t></is></c>'
        xml += '</row>'
    xml += '</sheetData></worksheet>'
    with ZipFile(path, 'w') as z:
        z.writestr('xl/workbook.xml', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr('xl/worksheets/sheet1.xml', xml)


def leaf(sku, quantity='1', **extra):
    return {'sku': sku, 'quantity': quantity, 'components': [], 'unit_net_pln': '999', 'line_net_pln': '999', **extra}


class PurchaseImportTests(unittest.TestCase):
    def test_explicit_pairs_exact_sku_and_conflicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'prices.xlsx'
            workbook(path, [(' 00123 ', 'nazwa', '10', '12.29'), ('X', '', '3', '3.69'), ('X', '', '4', '4.92'), ('BAD', '', '', '0'), ('ZERO', '', '0', '0')])
            before = hashlib.sha256(path.read_bytes()).hexdigest()
            prices, report = read_prices(path)
            self.assertEqual(prices['00123']['gross'], '12.29')  # never recomputed as 12.30
            self.assertEqual(prices['00123']['net'], '10')
            self.assertEqual(prices['ZERO']['net'], '0')
            self.assertNotIn('X', prices)
            self.assertNotIn('BAD', prices)
            self.assertNotIn('123', prices)
            self.assertEqual(report['conflictingSkus'], ['BAD', 'X'])
            self.assertEqual(before, hashlib.sha256(path.read_bytes()).hexdigest())

    def test_nested_bundle_uses_both_prices_and_no_old_cost_fallback(self):
        prices = {'A': {'net': '10', 'gross': '12.29', 'row': 2}, 'B': {'net': '5', 'gross': '5.40', 'row': 3}}
        row = {'status': 'active', 'sku': 'SET', 'offer_id': '7', 'offer_price_sellasist': '100', 'allegro_fees': {'keep': True},
               'purchase_price_net_pln': '999', 'purchase_bundle': {'components': [leaf('SUB', '2', components=[leaf('A', '1'), leaf('B', '3')])]}}
        source = {'offers': [row]}
        original = deepcopy(source)
        result = merge_prices(source, prices)['offers'][0]
        self.assertEqual(Decimal(result['purchase_price_net_pln']), 50)
        self.assertEqual(Decimal(result['purchase_price_gross_pln']), Decimal('56.98'))
        self.assertEqual(result['offer_price_sellasist'], '100')
        self.assertEqual(result['allegro_fees'], {'keep': True})
        self.assertEqual(source, original)
        del prices['B']
        result = merge_prices(source, prices)['offers'][0]
        self.assertIsNone(result['purchase_price_net_pln'])
        self.assertIsNone(result['purchase_price_gross_pln'])

    def test_own_sku_wins_over_bundle_and_import_preserves_workbook(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            file = directory / 'prices.xlsx'
            workbook(file, [('SET', '', '7', '8.50')])
            source = directory / 'offers.json'
            source.write_text(json.dumps({'offers': [{'status': 'active', 'sku': 'SET', 'purchase_bundle': {'components': [leaf('MISSING')]}}]}))
            original = file.read_bytes()
            report = import_prices(file, source, directory / 'output')
            row = json.loads((directory / 'output/current.json').read_text())['offers'][0]
            self.assertEqual(row['purchase_cost_method'], 'sku')
            self.assertEqual(row['purchase_price_net_pln'], '7')
            self.assertEqual(row['purchase_price_gross_pln'], '8.50')
            self.assertEqual(file.read_bytes(), original)
            self.assertEqual(report['direct'], 1)
            self.assertEqual(report['missing'], 0)

    def test_non_active_offers_are_rejected(self):
        with self.assertRaises(ValueError):
            merge_prices({'offers': [{'status': 'ended'}]}, {})


if __name__ == '__main__':
    unittest.main()
