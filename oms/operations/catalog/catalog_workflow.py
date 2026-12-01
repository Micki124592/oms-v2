"""Product preview, deterministic CSV preparation and tracked submission."""
from __future__ import annotations

import csv
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

from .catalog import CatalogClient, CatalogSchema, load_json, save_json, sha256, utc_now
from .catalog_validation import normalize_attributes, valid_gtin


def load_schema(directory: Path) -> CatalogSchema:
    return CatalogSchema(load_json(directory / "schema.json"))


def product_rows(path: Path) -> list[dict]:
    data = load_json(path)
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("products"), list):
        raise ValueError("Oczekiwany JSON: version=1 oraz lista products")
    if not data["products"] or any(not isinstance(p, dict) for p in data["products"]):
        raise ValueError("Lista products musi zawierać obiekty produktów")
    return data["products"]


def plan_products(products: list[dict], schema: CatalogSchema, client: CatalogClient | None = None,
                  *, check_images: bool = False, allow_existing: bool = False) -> dict:
    items, seen_ean, seen_sku = [], {}, {}
    for i, product in enumerate(products, 1):
        values, errors, warnings = normalize_attributes(product, schema, check_images=check_images)
        ean = values.get("EAN", "")
        try:
            attrs = schema.attributes(str(product.get("category_code") or ""))
        except ValueError:
            attrs = {}
        sku = next((values.get(code, "") for code, attr in attrs.items()
                    if any(r.get("type") == "SHOP_SKU" for r in attr.get("roles", []))), "")
        for value, seen, label in [(ean, seen_ean, "EAN"), (sku, seen_sku, "SKU katalogowe")]:
            if value and value in seen:
                previous = seen[value]
                message = f"Powtórzone {label}: wiersze {previous + 1} i {i}"
                errors.append(message)
                items[previous]["errors"].append(message)
                items[previous]["ready"] = False
            elif value:
                seen[value] = i - 1
        existing = None
        if client and valid_gtin(ean):
            try:
                found = client.find_products(ean)
                existing = [{"sku": v.get("product_sku"), "title": v.get("product_title"),
                             "ean": v.get("product_id"), "category_code": v.get("category_code")} for v in found]
                if found and not allow_existing:
                    errors.append("Produkt już istnieje w katalogu: sprawdź wariant i przygotuj ofertę zamiast nowej karty")
            except Exception as exc:
                # A failed lookup must never imply a missing product.
                errors.append(f"Nie udało się sprawdzić katalogu ({type(exc).__name__})")
        elif not client:
            warnings.append("Tryb offline: nie sprawdzono istnienia produktu w Empik")
        items.append({"row": i, "sellasist_id": product.get("sellasist_id"), "attributes": values,
                      "errors": errors, "warnings": warnings, "existing_products": existing, "ready": not errors})
    return {"generated_at": utc_now(), "catalog_checked": client is not None, "images_checked": check_images,
            "ready": sum(item["ready"] for item in items), "total": len(items), "items": items}


def render_csv(plan: dict) -> str:
    if plan["ready"] != plan["total"]:
        raise ValueError("Nie utworzono importu: popraw wszystkie błędy w raporcie")
    columns = sorted({key for item in plan["items"] for key in item["attributes"]})
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns, delimiter=";", lineterminator="\n")
    writer.writeheader()
    for item in plan["items"]:
        writer.writerow(item["attributes"])
    return stream.getvalue()


def build_import(input_path: Path, output: Path, schema_dir: Path, client: CatalogClient | None,
                 *, check_images: bool = False) -> dict:
    if output.resolve() == input_path.resolve():
        raise ValueError("Plik importu nie może zastąpić pliku źródłowego")
    schema = load_schema(schema_dir)
    plan = plan_products(product_rows(input_path), schema, client, check_images=check_images)
    report = output.with_suffix(output.suffix + ".validation.json")
    save_json(report, plan)
    text = render_csv(plan)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(text, encoding="utf-8-sig", newline="")
    manifest = {"version": 1, "generated_at": utc_now(), "csv_sha256": sha256(output),
                "input_path": str(input_path.resolve()), "input_sha256": sha256(input_path),
                "schema_dir": str(schema_dir.resolve()), "schema_sha256": sha256(schema_dir / "schema.json"),
                "validation_report": str(report.resolve()), "rows": plan["total"]}
    save_json(output.with_suffix(output.suffix + ".manifest.json"), manifest)
    return plan


def verify_manifest(path: Path) -> dict:
    manifest = load_json(path.with_suffix(path.suffix + ".manifest.json"))
    if manifest.get("version") != 1 or manifest.get("csv_sha256") != sha256(path):
        raise ValueError("Plik CSV został zmieniony; wygeneruj import ponownie")
    if manifest.get("input_sha256") != sha256(Path(manifest["input_path"])):
        raise ValueError("Dane źródłowe zostały zmienione; wygeneruj import ponownie")
    if manifest.get("schema_sha256") != sha256(Path(manifest["schema_dir"]) / "schema.json"):
        raise ValueError("Schemat został zmieniony; wygeneruj import ponownie")
    return manifest


def submit_import(path: Path, client: CatalogClient | None, history_dir: Path, *, apply: bool = False) -> dict:
    manifest = verify_manifest(path)
    if not apply:
        return {"mode": "dry-run", "rows": manifest["rows"], "file": str(path), "sent": False}
    if client is None:
        raise ValueError("Brak klienta Empik")
    schema = load_schema(Path(manifest["schema_dir"]))
    schema.require_fresh(client.client.base_url)
    plan = plan_products(product_rows(Path(manifest["input_path"])), schema, client, check_images=True)
    expected = b"\xef\xbb\xbf" + render_csv(plan).encode("utf-8")
    if expected != path.read_bytes():
        raise ValueError("CSV nie jest zgodny z ponownie sprawdzonym planem")
    history_dir.mkdir(parents=True, exist_ok=True)
    attempt_file = history_dir / (manifest["csv_sha256"] + ".json")
    attempt = {"attempted_at": utc_now(), "csv_sha256": manifest["csv_sha256"], "rows": manifest["rows"],
               "state": "submission_unknown", "api_base_url": client.client.base_url,
               "shop_id": client.shop_id, "note": "Wysłanie nie potwierdza akceptacji produktu ani aktywności oferty"}
    try:
        with attempt_file.open("x", encoding="utf-8") as handle:
            import json
            json.dump(attempt, handle, ensure_ascii=False, indent=2)
    except FileExistsError as exc:
        raise ValueError("Ten plik był już wysyłany lub wynik próby jest nieznany. Sprawdź historię i panel Empik; nie ponawiam wysyłki.") from exc
    try:
        result = client.import_products(path)
    except Exception:
        # Keep the unknown outcome on disk, even if the process is interrupted.
        raise
    attempt.update({"state": "submitted", "import_id": str(result["import_id"]), "response": result})
    save_json(attempt_file, attempt)
    return attempt


def record_status(client: CatalogClient, import_id: str, history_dir: Path) -> dict:
    value = client.status(import_id)
    # Do not translate COMPLETE into product acceptance or active selling offers.
    result = {"checked_at": utc_now(), "import_id": import_id, "api_response": value,
              "catalog_acceptance_verified": False, "offer_activity_verified": False}
    from .catalog import import_token
    save_json(history_dir / ("status-" + import_token(import_id) + ".json"), result)
    return result
