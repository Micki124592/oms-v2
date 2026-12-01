import copy
import unittest

from oms.operations.links import audit_links


class LinkAuditTests(unittest.TestCase):
    def setUp(self):
        self.product = {'panel': 'ono_plus', 'id': '7', 'model': 'Terra', 'variant': 'czarny',
                        'kind': 'set', 'quantity': 1, 'ean': '001234',
                        'components': [{'sku': 'bottle', 'quantity': 4}, {'sku': 'machine', 'quantity': 1}]}
        self.offer = {**copy.deepcopy(self.product), 'channel': 'allegro', 'account': 'konto_testowe', 'id': 'offer-1', 'product_id': '7'}

    def status(self, offer=None, products=None):
        return audit_links([self.offer if offer is None else offer], [self.product] if products is None else products)['rows'][0]

    def test_same_ean_does_not_hide_variant_mismatch(self):
        self.offer['variant'] = 'biały'
        self.assertEqual(self.status()['status'], 'mismatch')
        self.assertIn('variant', self.status()['differences'])

    def test_same_ean_does_not_hide_bottle_count_mismatch(self):
        self.offer['components'][0]['quantity'] = 5
        self.assertIn('components', self.status()['differences'])

    def test_panel_is_part_of_link_identity(self):
        self.offer['panel'] = 'onoplus'
        self.assertEqual(self.status()['status'], 'target_missing')

    def test_missing_fields_require_review(self):
        del self.offer['variant']
        self.assertEqual(self.status()['status'], 'needs_review')

    def test_components_order_and_split_quantities(self):
        self.offer['components'] = [{'sku': 'machine', 'quantity': 1}, {'sku': 'bottle', 'quantity': 2}, {'sku': 'bottle', 'quantity': 2}]
        self.assertEqual(self.status()['status'], 'confirmed')

    def test_ambiguous_target_never_confirms(self):
        self.assertEqual(self.status(products=[self.product, self.product])['status'], 'ambiguous_target')

    def test_missing_link_not_inferred_from_ean(self):
        del self.offer['product_id']
        self.assertEqual(self.status()['status'], 'missing_link')

    def test_market_is_required_for_emag_and_scopes_duplicate_ids(self):
        self.offer['channel'] = 'emag'
        with self.assertRaises(ValueError):
            self.status()
        self.offer['market'] = 'ro'
        other = {**self.offer, 'market': 'hu'}
        self.assertEqual(audit_links([self.offer, other], [self.product])['summary'], {'confirmed': 2})

    def test_nonpositive_component_quantity_requires_review(self):
        self.offer['components'][0]['quantity'] = True
        self.assertEqual(self.status()['status'], 'needs_review')

    def test_numeric_id_rejected_to_preserve_leading_zeroes(self):
        self.offer['product_id'] = 7
        with self.assertRaises(ValueError):
            self.status()


if __name__ == '__main__':
    unittest.main()
