from decimal import Decimal
from pathlib import Path
import csv
import tempfile
import unittest

from oms.operations.catalog.empik import (
    EmpikOffer,
    empik_offer_from_row,
    write_delete_csv,
    write_import_csv,
)
from oms.operations.catalog.empik_mapping import (
    EmpikMappingRow,
    EmpikMappingTable,
    write_empik_mapping_template_from_offers,
)
from oms.operations.catalog.empik_sync import (
    build_empik_delete_unmapped_plan,
    build_empik_sync_plan,
)
from oms.operations.catalog.sellasist import SellasistSku


def make_sku(**kwargs):
    data = {
        "source_type": "variant",
        "sellasist_id": 10,
        "product_id": 1,
        "symbol": "ABC",
        "catalog_number": "",
        "ean": "5901234123457",
        "quantity": 7,
        "price": Decimal("12.30"),
        "raw": {},
    }
    data.update(kwargs)
    return SellasistSku(**data)


def make_offer(**kwargs):
    data = {
        "shop_sku": "EMP-ABC",
        "product_id": "5901234123457",
        "product_id_type": "EAN",
        "price": Decimal("10.00"),
        "quantity": 3,
        "state_code": "11",
        "raw": {},
    }
    data.update(kwargs)
    return EmpikOffer(**data)


class EmpikTests(unittest.TestCase):
    def test_build_empik_sync_plan_maps_offer_to_sellasist(self):
        mapping = EmpikMappingTable(
            [
                EmpikMappingRow(
                    empik_sku="EMP-ABC",
                    sellasist_source_type="variant",
                    sellasist_id=10,
                    sellasist_symbol="ABC",
                    product_id="",
                    product_id_type="EAN",
                    enabled=True,
                    price_multiplier=Decimal("1.10"),
                    price_offset=Decimal("2"),
                )
            ]
        )

        plan = build_empik_sync_plan([make_offer()], [make_sku()], mapping)

        self.assertEqual(len(plan.updates), 1)
        self.assertEqual(plan.updates[0].empik_sku, "EMP-ABC")
        self.assertEqual(plan.updates[0].product_id, "5901234123457")
        self.assertEqual(plan.updates[0].product_id_type, "EAN")
        self.assertEqual(plan.updates[0].price, Decimal("15.53"))
        self.assertEqual(plan.updates[0].quantity, 7)

    def test_empik_offer_from_row_accepts_mirakl_product_sku_shape(self):
        offer = empik_offer_from_row(
            {
                "shop_sku": "EMP-ABC",
                "product_sku": "SHOP-ABC",
                "price": "19.99",
                "quantity": "4",
            }
        )

        self.assertEqual(offer.shop_sku, "EMP-ABC")
        self.assertEqual(offer.product_id, "SHOP-ABC")
        self.assertEqual(offer.product_id_type, "SHOP_SKU")
        self.assertEqual(offer.price, Decimal("19.99"))
        self.assertEqual(offer.quantity, 4)

    def test_empik_offer_from_row_prefers_ean_reference(self):
        offer = empik_offer_from_row(
            {
                "shop_sku": "EMP-ABC",
                "product_sku": "1251227684",
                "product_references": [
                    {"reference": "5901234123457", "reference_type": "EAN"}
                ],
            }
        )

        self.assertEqual(offer.product_id, "5901234123457")
        self.assertEqual(offer.product_id_type, "EAN")

    def test_mapping_template_from_offers_matches_by_ean(self):
        offer = empik_offer_from_row(
            {
                "shop_sku": "EMP-ABC",
                "product_references": [
                    {"reference": "5901234123457", "reference_type": "EAN"}
                ],
            }
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "mapping.csv"
            count = write_empik_mapping_template_from_offers(
                path,
                [offer],
                [make_sku(symbol="SELL-ABC")],
            )
            with path.open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))

        self.assertEqual(count, 1)
        self.assertEqual(rows[0]["empik_sku"], "EMP-ABC")
        self.assertEqual(rows[0]["sellasist_symbol"], "SELL-ABC")
        self.assertEqual(rows[0]["product_id"], "5901234123457")
        self.assertEqual(rows[0]["enabled"], "true")

    def test_write_import_csv_uses_mirakl_semicolon_columns(self):
        mapping = EmpikMappingTable(
            [
                EmpikMappingRow(
                    empik_sku="EMP-ABC",
                    sellasist_source_type="variant",
                    sellasist_id=10,
                    sellasist_symbol="ABC",
                    product_id="5901234123457",
                    product_id_type="EAN",
                    enabled=True,
                    price_multiplier=Decimal("1"),
                    price_offset=Decimal("0"),
                )
            ]
        )
        plan = build_empik_sync_plan([make_offer()], [make_sku()], mapping)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "empik.csv"
            count = write_import_csv(path, plan.updates)
            with path.open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle, delimiter=";"))

        self.assertEqual(count, 1)
        self.assertEqual(rows[0]["sku"], "EMP-ABC")
        self.assertEqual(rows[0]["product-id"], "5901234123457")
        self.assertEqual(rows[0]["product-id-type"], "EAN")
        self.assertEqual(rows[0]["price"], "12.30")
        self.assertEqual(rows[0]["quantity"], "7")
        self.assertEqual(rows[0]["update-delete"], "update")

    def test_delete_unmapped_plan_keeps_only_enabled_mapping(self):
        mapping = EmpikMappingTable(
            [
                EmpikMappingRow(
                    empik_sku="KEEP",
                    sellasist_source_type="variant",
                    sellasist_id=10,
                    sellasist_symbol="ABC",
                    product_id="5901234123457",
                    product_id_type="EAN",
                    enabled=True,
                    price_multiplier=Decimal("1"),
                    price_offset=Decimal("0"),
                ),
                EmpikMappingRow(
                    empik_sku="DELETE-DISABLED",
                    sellasist_source_type="",
                    sellasist_id=None,
                    sellasist_symbol="",
                    product_id="5900000000000",
                    product_id_type="EAN",
                    enabled=False,
                    price_multiplier=Decimal("1"),
                    price_offset=Decimal("0"),
                ),
            ]
        )

        plan = build_empik_delete_unmapped_plan(
            [
                make_offer(shop_sku="KEEP"),
                make_offer(shop_sku="DELETE-DISABLED"),
                make_offer(shop_sku="DELETE-MISSING"),
            ],
            mapping,
        )

        self.assertEqual([offer.shop_sku for offer in plan.keep], ["KEEP"])
        self.assertEqual(
            [delete.empik_sku for delete in plan.deletes],
            ["DELETE-DISABLED", "DELETE-MISSING"],
        )

    def test_write_delete_csv_marks_rows_as_delete(self):
        mapping = EmpikMappingTable([])
        plan = build_empik_delete_unmapped_plan([make_offer(shop_sku="OLD")], mapping)

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "delete.csv"
            count = write_delete_csv(path, plan.deletes)
            with path.open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle, delimiter=";"))

        self.assertEqual(count, 1)
        self.assertEqual(rows[0]["sku"], "OLD")
        self.assertEqual(rows[0]["update-delete"], "delete")
        self.assertEqual(rows[0]["price"], "")
        self.assertEqual(rows[0]["quantity"], "")


if __name__ == "__main__":
    unittest.main()
