from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

from .http_client import JsonHttpClient


@dataclass(frozen=True)
class SellasistSku:
    source_type: str
    sellasist_id: int
    product_id: int
    symbol: str
    catalog_number: str
    ean: str
    quantity: int
    price: Decimal
    raw: dict[str, Any]

    @property
    def identity(self) -> str:
        return f"{self.source_type}:{self.sellasist_id}"


class SellasistClient:
    def __init__(self, base_url: str, api_key: str, http: JsonHttpClient | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.http = http or JsonHttpClient()

    def get_product(self, product_id: int) -> dict[str, Any]:
        """Full product content, including descriptions, images and qualities."""
        response = self.http.request(
            "GET", f"{self.base_url}/products/{product_id}",
            headers={"apiKey": self.api_key},
        )
        if not isinstance(response.data, dict):
            raise ValueError("Sellasist zwrócił nieprawidłowe szczegóły produktu")
        return response.data

    def get_products_bulk(self, *, limit: int = 100, offset: int = 0) -> Any:
        response = self.http.request(
            "GET",
            f"{self.base_url}/products_bulk",
            headers={"apiKey": self.api_key},
            query={"limit": limit, "offset": offset},
        )
        return response.data

    def iter_products_bulk(self, *, page_size: int = 100) -> Iterable[dict[str, Any]]:
        offset = 0
        while True:
            payload = self.get_products_bulk(limit=page_size, offset=offset)
            rows = normalize_collection(payload)
            if not rows:
                break
            yield from rows
            if len(rows) < page_size:
                break
            offset += page_size

    def iter_skus(
        self,
        *,
        page_size: int = 100,
        price_source: str = "effective",
        include_archived: bool = False,
        stock_max: int | None = None,
    ) -> Iterable[SellasistSku]:
        for product in self.iter_products_bulk(page_size=page_size):
            if product.get("archived") and not include_archived:
                continue
            product_id = int_or_zero(product.get("product_id") or product.get("id"))
            variants = normalize_collection(product.get("variants"))
            if variants:
                for variant in variants:
                    variant_id = int_or_zero(variant.get("id") or variant.get("variant_id"))
                    if not variant_id:
                        continue
                    yield build_sku(
                        "variant",
                        variant_id,
                        product_id,
                        variant,
                        product,
                        price_source,
                        stock_max,
                    )
            else:
                if not product_id:
                    continue
                yield build_sku(
                    "product",
                    product_id,
                    product_id,
                    product,
                    {},
                    price_source,
                    stock_max,
                )


def normalize_collection(payload: Any) -> list[dict[str, Any]]:
    if payload is None:
        return []
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("data", "items", "products", "rows", "result"):
            value = payload.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]
        if "product_id" in payload or "id" in payload:
            return [payload]
    return []


def build_sku(
    source_type: str,
    sellasist_id: int,
    product_id: int,
    row: dict[str, Any],
    parent: dict[str, Any],
    price_source: str,
    stock_max: int | None,
) -> SellasistSku:
    quantity = int_or_zero(row.get("quantity"))
    if stock_max is not None:
        quantity = min(quantity, stock_max)

    return SellasistSku(
        source_type=source_type,
        sellasist_id=sellasist_id,
        product_id=product_id,
        symbol=str(row.get("symbol") or parent.get("symbol") or "").strip(),
        catalog_number=str(
            row.get("catalog_number") or parent.get("catalog_number") or ""
        ).strip(),
        ean=str(row.get("ean") or parent.get("ean") or "").strip(),
        quantity=quantity,
        price=choose_price(row, parent, price_source),
        raw=row,
    )


def choose_price(
    row: dict[str, Any], parent: dict[str, Any], price_source: str
) -> Decimal:
    price = decimal_or_zero(row.get("price", parent.get("price")))
    promo = decimal_or_zero(row.get("price_promo", parent.get("price_promo")))
    promotion = truthy(row.get("promotion", parent.get("promotion")))

    if price_source == "promo":
        return promo
    if price_source == "base":
        return price
    if promotion and promo > 0:
        return promo
    return price


def decimal_or_zero(value: Any) -> Decimal:
    if value in (None, ""):
        return Decimal("0")
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return Decimal("0")


def int_or_zero(value: Any) -> int:
    if value in (None, ""):
        return 0
    try:
        return int(Decimal(str(value)))
    except (InvalidOperation, ValueError):
        return 0


def truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value).strip().lower() in {"1", "true", "yes", "y", "tak", "on"}
