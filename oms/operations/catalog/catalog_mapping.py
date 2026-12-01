"""Explicit, reviewable mapping of Sellasist content to Empik attributes."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from .catalog import CatalogSchema


def first_image(product: dict) -> str:
    images = product.get("images") or []
    if isinstance(images, str):
        images = [images]
    if isinstance(images, dict):
        images = list(images.values())
    for item in images:
        if isinstance(item, str):
            return item
        if isinstance(item, dict):
            for key in ("original_url", "url", "image_url"):
                if item.get(key):
                    return str(item[key])
    return ""


def description_text(product: dict) -> str:
    value = product.get("description") or ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        # Prefer a nonempty universal description; retain HTML without inventing text.
        cells = [v for v in value if isinstance(v, dict) and v.get("content")]
        cells.sort(key=lambda v: "uniwersal" not in str(v.get("datacell_name", "")).lower())
        return str(cells[0]["content"]) if cells else ""
    return ""


def product_draft(product: dict, category: str, schema: CatalogSchema) -> dict:
    attrs = schema.attributes(category)
    source = {
        "CATEGORY": category,
        "SHOP_SKU": str(product.get("symbol") or product.get("catalog_number") or product.get("ean") or ""),
        "TITLE": str(product.get("title") or ""),
        "DESCRIPTION": description_text(product),
        "MAIN_IMAGE": first_image(product),
        "UNIQUE_IDENTIFIER": str(product.get("ean") or ""),
    }
    mapped = {}
    for code, attr in attrs.items():
        value = ""
        for role in attr.get("roles", []):
            role_type = role.get("type")
            if role_type == "UNIQUE_IDENTIFIER":
                params = {p.get("name"): p.get("value") for p in role.get("parameters", [])}
                if params.get("code") != "EAN":
                    continue
            value = source.get(role_type, "")
            if value:
                break
        if code == "VAT_VALUE" and product.get("vat") is not None:
            try:
                vat = format(Decimal(str(product["vat"]).rstrip("%")).normalize(), "f")
                value = schema.resolve_value(attr, vat + "%")
            except (ValueError, InvalidOperation):
                value = ""
        if value or attr.get("required") or attr.get("requirement_level") == "REQUIRED":
            mapped[code] = value
    return {
        "sellasist_id": product.get("id"), "category_code": category,
        "reviewed": False, "attributes": mapped,
        "source_note": "Sprawdź kategorię, EAN, model, liczbę sztuk, opis i zdjęcia. Uzupełnij puste pola i ustaw reviewed=true.",
    }
