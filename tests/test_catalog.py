from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from oms.operations.catalog.catalog import CatalogClient, CatalogSchema, load_json, save_json, utc_now
from oms.operations.catalog.catalog_mapping import product_draft
from oms.operations.catalog.catalog_validation import normalize_attributes, public_url, valid_gtin
from oms.operations.catalog.catalog_workflow import build_import, plan_products, record_status, submit_import
from oms.operations.catalog.empik import EmpikClient
from oms.operations.catalog.http_client import ApiError
from oms.operations.catalog.cli import build_parser, main


def schema_data():
    def attr(code, typ="TEXT", *, role=None, level="", **kw):
        return dict(code=code, type=typ, required=True, hierarchy_code=level,
                    roles=[dict(type=role)] if role else [], **kw)
    return {
        "fetched_at": utc_now(), "api_base_url": "https://example.com/api",
        "hierarchies": [{"code": "A", "parent_code": "", "label": "Root"},
                        {"code": "A1", "parent_code": "A", "label": "Leaf"}],
        "attributes": [attr("CAT", role="CATEGORY"), attr("SKU", role="SHOP_SKU", validations="MAX_LENGTH|26"),
                       attr("TITLE", role="TITLE"), attr("DESC", "LONG_TEXT", role="DESCRIPTION"),
                       attr("EAN"), attr("IMAGE", "MEDIA", role="MAIN_IMAGE",
                            type_parameters=[dict(name="TYPE", value="IMAGE")]),
                       attr("BRAND", "LIST", level="A", values_list="brands"),
                       attr("VAT_VALUE", "LIST", values_list="VAT")],
        "values_lists": [{"code": "brands", "values": [{"code": "b1", "label": "Acme"}]},
                         {"code": "VAT", "values": [{"code": "7", "label": "23%"}]}],
    }


def product():
    return {"sellasist_id": 1, "category_code": "A1", "reviewed": True,
            "attributes": {"CAT": "A1", "SKU": "SKU1", "TITLE": "Product",
                           "DESC": "Opis produktu. " * 25, "EAN": "5901234123457",
                           "IMAGE": "https://example.com/image.jpg", "BRAND": "Acme", "VAT_VALUE": "23%"}}


class FakeCatalog:
    def __init__(self, found=None, fail=False):
        self.client = EmpikClient("https://example.com/api", "secret")
        self.shop_id = "1"
        self.found = found or []
        self.fail = fail
        self.submissions = 0

    def find_products(self, ean):
        return self.found

    def import_products(self, path):
        self.submissions += 1
        if self.fail:
            raise ApiError("Timeout: unknown outcome")
        return {"import_id": 123}

    def status(self, import_id):
        return {"import_status": "COMPLETE"}


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.schema = CatalogSchema(schema_data())

    def test_inheritance_and_most_specific_override(self):
        data = schema_data()
        data["attributes"].append(dict(code="BRAND", type="TEXT", required=False, hierarchy_code="A1"))
        attrs = CatalogSchema(data).attributes("A1")
        self.assertEqual(attrs["BRAND"]["type"], "TEXT")
        self.assertIn("SKU", attrs)

    def test_dictionary_labels_are_converted_to_operator_codes(self):
        values, errors, warnings = normalize_attributes(product(), self.schema)
        self.assertEqual(errors, [])
        self.assertEqual(values["VAT_VALUE"], "7")
        self.assertEqual(values["BRAND"], "b1")
        self.assertTrue(warnings)

    def test_invalid_gtin_missing_required_and_unknown_value_block(self):
        p = product()
        p["attributes"].update(EAN="5901234123458", BRAND="Unknown", SKU="")
        _, errors, _ = normalize_attributes(p, self.schema)
        self.assertTrue(any("EAN" in e for e in errors))
        self.assertTrue(any("BRAND" in e for e in errors))
        self.assertTrue(any("SKU" in e for e in errors))

    def test_same_ean_blocks_both_products(self):
        plan = plan_products([product(), product()], self.schema)
        self.assertEqual(plan["ready"], 0)
        self.assertTrue(all(item["errors"] for item in plan["items"]))

    def test_existing_catalog_product_is_not_created_again(self):
        plan = plan_products([product()], self.schema, FakeCatalog([{"product_sku": "existing", "product_title": "Product"}]))
        self.assertEqual(plan["ready"], 0)
        self.assertEqual(plan["items"][0]["existing_products"][0]["sku"], "existing")

    def test_failed_lookup_cannot_be_treated_as_missing_product(self):
        client = FakeCatalog()
        with patch.object(client, "find_products", side_effect=ApiError("HTTP 403")):
            self.assertEqual(plan_products([product()], self.schema, client)["ready"], 0)

    def test_review_required_and_missing_image(self):
        p = product()
        p["reviewed"] = False
        p["attributes"]["IMAGE"] = ""
        self.assertEqual(plan_products([p], self.schema)["ready"], 0)

    def test_local_and_credential_urls_rejected(self):
        for url in ["http://127.0.0.1/a", "http://localhost/a", "https://user:pass@example.com/x", "file:///x", "http://169.254.169.254/a"]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                public_url(url)

    def test_dns_private_url_rejected(self):
        with patch("oms.operations.catalog.catalog_validation.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("10.0.0.1", 443))]):
            with self.assertRaises(ValueError):
                public_url("https://example.com/x", resolve=True)

    def test_empty_description_cells_do_not_become_description(self):
        draft = product_draft({"id": 1, "ean": "5901234123457", "title": "Product", "description": [{"datacell_name": "Opis", "content": None}]}, "A1", self.schema)
        self.assertEqual(draft["attributes"]["DESC"], "")
        self.assertFalse(draft["reviewed"])

    def test_stale_schema_blocks_send(self):
        data = schema_data()
        data["fetched_at"] = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat()
        with self.assertRaises(ValueError):
            CatalogSchema(data).require_fresh("https://example.com/api")

    def test_description_local_images_and_active_html_block(self):
        for extra in ['<img src="file:///C:/photo.jpg">', '<script>alert(1)</script>', '<a href="https://example.com">link</a>']:
            p = product()
            p["attributes"]["DESC"] += extra
            _, errors, _ = normalize_attributes(p, self.schema)
            self.assertTrue(any("DESC" in e for e in errors))

    def test_partial_schema_cannot_silently_validate_another_category(self):
        data = schema_data()
        data["scope"] = ["other"]
        self.assertEqual(plan_products([product()], CatalogSchema(data))["ready"], 0)

    def test_p31_mismatched_reference_is_rejected(self):
        client = EmpikClient("https://example.com/api", "secret")
        with patch.object(client, "request", return_value={"products": [{"product_id": "wrong", "product_id_type": "EAN"}]}):
            with self.assertRaises(ValueError):
                CatalogClient(client).find_products("5901234123457")

    def test_new_offers_require_existing_catalog_and_matching_sellasist_ean(self):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        from oms.operations.catalog.catalog_cli import build_new_offers
        settings = SimpleNamespace(empik_price_source="effective", empik_stock_max=5,
            empik_default_state_code="11", empik_default_leadtime_to_ship="2", empik_default_logistic_class="")
        sellasist = MagicMock()
        sellasist.get_product.return_value = dict(ean="5901234123457", symbol="SKU1", price="12.50", quantity=8)
        with self.assertRaises(ValueError):
            build_new_offers(settings, [product()], FakeCatalog(), sellasist)
        offers = build_new_offers(settings, [product()], FakeCatalog([{"product_id": "5901234123457"}]), sellasist)
        self.assertEqual(offers[0].quantity, 5)
        self.assertEqual(str(offers[0].price), "12.50")
        sellasist.get_product.return_value["ean"] = "other"
        with self.assertRaises(ValueError):
            build_new_offers(settings, [product()], FakeCatalog([{}]), sellasist)

    def prepared(self, root):
        source, output = root / "products.json", root / "products.csv"
        save_json(root / "schema.json", schema_data())
        save_json(source, {"version": 1, "products": [product()]})
        build_import(source, output, root, None)
        return source, output

    def test_dry_run_does_not_construct_network_client_or_create_submission(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, output = self.prepared(root)
            with patch("oms.operations.catalog.catalog_cli.client_from_settings", side_effect=AssertionError("network")):
                self.assertEqual(main(["catalog-import", "--file", str(output), "--history-dir", str(root / "history")]), 0)
            self.assertFalse((root / "history").exists())

    def test_manifest_blocks_modified_csv_and_input(self):
        for target in ["csv", "input"]:
            with self.subTest(target=target), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source, output = self.prepared(root)
                path = output if target == "csv" else source
                path.write_bytes(path.read_bytes() + b" ")
                with self.assertRaises(ValueError):
                    submit_import(output, FakeCatalog(), root / "history", apply=True)

    def test_submission_once_and_no_acceptance_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, output = self.prepared(root)
            client = FakeCatalog()
            with patch("oms.operations.catalog.catalog_validation.check_media"):
                result = submit_import(output, client, root / "history", apply=True)
                self.assertEqual(result["state"], "submitted")
                with self.assertRaises(ValueError):
                    submit_import(output, client, root / "history", apply=True)
            self.assertEqual(client.submissions, 1)
            status = record_status(client, "123", root / "history")
            self.assertFalse(status["catalog_acceptance_verified"])
            self.assertFalse(status["offer_activity_verified"])

    def test_unknown_submission_outcome_blocks_retries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            _, output = self.prepared(root)
            client = FakeCatalog(fail=True)
            with patch("oms.operations.catalog.catalog_validation.check_media"):
                with self.assertRaises(ApiError):
                    submit_import(output, client, root / "history", apply=True)
                with self.assertRaises(ValueError):
                    submit_import(output, client, root / "history", apply=True)
            self.assertEqual(client.submissions, 1)
            receipt = load_json(next((root / "history").glob("*.json")))
            self.assertEqual(receipt["state"], "submission_unknown")

    def test_all_new_commands_parse(self):
        parser = build_parser()
        for args in [["catalog-schema"], ["catalog-export-source", "--product-id", "1", "--category", "A1"],
                     ["catalog-plan", "--input", "x.json", "--offline"],
                     ["catalog-build-import", "--input", "x.json"], ["catalog-import", "--file", "x.csv"],
                     ["catalog-import-status", "--import-id", "123"],
                     ["catalog-import-report", "--import-id", "123", "--output", "x.csv"],
                     ["catalog-build-offers", "--input", "x.json"]]:
            self.assertTrue(parser.parse_args(args).command.startswith("catalog-"))

    def test_p31_query_and_binary_report(self):
        client = EmpikClient("https://example.com/api", "secret")
        with patch.object(client, "request", return_value={"products": []}) as call:
            self.assertEqual(CatalogClient(client).find_products("5901234123457"), [])
            self.assertEqual(call.call_args.kwargs["query"]["product_references"], "EAN|5901234123457")
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = b"\xef\xbb\xbfsku;errors\r\na;error\r\n"
        response.headers = {"Content-Type": "text/csv"}
        with tempfile.TemporaryDirectory() as directory, patch("oms.operations.catalog.catalog.urlopen", return_value=response):
            path = Path(directory) / "report.csv"
            CatalogClient(client).download_report("123", "errors", path)
            self.assertEqual(path.read_bytes(), response.read.return_value)

    def test_p41_uses_multipart_operator_format_and_does_not_retry(self):
        from urllib.error import URLError
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "products.csv"
            path.write_text("SKU;TITLE\nx;y\n", encoding="utf-8")
            with patch("oms.operations.catalog.catalog.urlopen", side_effect=URLError("timeout")) as call:
                with self.assertRaises(ApiError):
                    CatalogClient(EmpikClient("https://example.com/api", "secret"), "42").import_products(path)
                self.assertEqual(call.call_count, 1)
                request = call.call_args.args[0]
                self.assertIn("/products/imports?shop_id=42", request.full_url)
                self.assertIn(b'name="operator_format"\r\n\r\ntrue', request.data)


if __name__ == "__main__":
    unittest.main()
