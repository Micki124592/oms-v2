from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import csv
from pathlib import Path
from typing import Iterable

from .empik import EmpikOffer
from .sellasist import SellasistSku


EMPIK_MAPPING_COLUMNS = [
    "empik_sku",
    "sellasist_source_type",
    "sellasist_id",
    "sellasist_symbol",
    "product_id",
    "product_id_type",
    "enabled",
    "price_multiplier",
    "price_offset",
]


@dataclass(frozen=True)
class EmpikMappingRow:
    empik_sku: str
    sellasist_source_type: str
    sellasist_id: int | None
    sellasist_symbol: str
    product_id: str
    product_id_type: str
    enabled: bool
    price_multiplier: Decimal
    price_offset: Decimal

    @property
    def identity_key(self) -> str | None:
        if self.sellasist_source_type and self.sellasist_id is not None:
            return f"{self.sellasist_source_type}:{self.sellasist_id}"
        return None


class EmpikMappingTable:
    def __init__(self, rows: Iterable[EmpikMappingRow]):
        self.rows = list(rows)
        self.by_empik_sku = {
            row.empik_sku: row for row in self.rows if row.empik_sku and row.enabled
        }
        self.by_symbol = {
            row.sellasist_symbol: row
            for row in self.rows
            if row.sellasist_symbol and row.enabled
        }

    @classmethod
    def load(cls, path: Path) -> "EmpikMappingTable":
        if not path.exists():
            raise FileNotFoundError(
                f"Brak pliku mapowania Empik: {path}. Wygeneruj go komenda empik-export-mapping-template."
            )
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            return cls(parse_empik_mapping_row(row) for row in csv.DictReader(handle))

    def find_by_sku(self, empik_sku: str) -> EmpikMappingRow | None:
        return self.by_empik_sku.get(empik_sku)

    def find_for_sellasist(self, sku: SellasistSku) -> EmpikMappingRow | None:
        return self.by_symbol.get(sku.symbol)


def parse_empik_mapping_row(row: dict[str, str]) -> EmpikMappingRow:
    sellasist_id = row.get("sellasist_id", "").strip()
    return EmpikMappingRow(
        empik_sku=row.get("empik_sku", "").strip(),
        sellasist_source_type=row.get("sellasist_source_type", "").strip().lower(),
        sellasist_id=int(sellasist_id) if sellasist_id else None,
        sellasist_symbol=row.get("sellasist_symbol", "").strip(),
        product_id=row.get("product_id", "").strip(),
        product_id_type=(row.get("product_id_type", "").strip() or "EAN"),
        enabled=parse_bool(row.get("enabled", "true")),
        price_multiplier=parse_decimal(row.get("price_multiplier", "1"), Decimal("1")),
        price_offset=parse_decimal(row.get("price_offset", "0"), Decimal("0")),
    )


def write_empik_mapping_template(path: Path, skus: Iterable[SellasistSku]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=EMPIK_MAPPING_COLUMNS)
        writer.writeheader()
        for sku in skus:
            writer.writerow(
                {
                    "empik_sku": sku.symbol,
                    "sellasist_source_type": sku.source_type,
                    "sellasist_id": sku.sellasist_id,
                    "sellasist_symbol": sku.symbol,
                    "product_id": sku.ean or sku.catalog_number,
                    "product_id_type": "EAN" if sku.ean else "SHOP_SKU",
                    "enabled": "true",
                    "price_multiplier": "1",
                    "price_offset": "0",
                }
            )
            count += 1
    return count


def write_empik_mapping_template_from_offers(
    path: Path,
    offers: Iterable[EmpikOffer],
    skus: Iterable[SellasistSku],
    *,
    default_product_id_type: str = "EAN",
) -> int:
    skus_list = list(skus)
    by_symbol = {normalize_key(sku.symbol): sku for sku in skus_list if sku.symbol}
    by_ean = {normalize_key(sku.ean): sku for sku in skus_list if sku.ean}
    by_catalog = {
        normalize_key(sku.catalog_number): sku
        for sku in skus_list
        if sku.catalog_number
    }

    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=EMPIK_MAPPING_COLUMNS)
        writer.writeheader()
        for offer in offers:
            sku = match_sellasist_for_offer(offer, by_symbol, by_ean, by_catalog)
            product_id = offer.product_id or (sku.ean if sku else "")
            product_id_type = offer.product_id_type or default_product_id_type
            writer.writerow(
                {
                    "empik_sku": offer.shop_sku,
                    "sellasist_source_type": sku.source_type if sku else "",
                    "sellasist_id": sku.sellasist_id if sku else "",
                    "sellasist_symbol": sku.symbol if sku else "",
                    "product_id": product_id,
                    "product_id_type": product_id_type,
                    "enabled": "true" if sku else "false",
                    "price_multiplier": "1",
                    "price_offset": "0",
                }
            )
            count += 1
    return count


def match_sellasist_for_offer(
    offer: EmpikOffer,
    by_symbol: dict[str, SellasistSku],
    by_ean: dict[str, SellasistSku],
    by_catalog: dict[str, SellasistSku],
) -> SellasistSku | None:
    candidates = [offer.shop_sku, offer.product_id]
    for value in candidates:
        key = normalize_key(value)
        if not key:
            continue
        for index in (by_symbol, by_ean, by_catalog):
            sku = index.get(key)
            if sku:
                return sku
    return None


def normalize_key(value: str) -> str:
    return str(value or "").strip().upper()


def parse_bool(value: str | None) -> bool:
    if value is None or value == "":
        return True
    return value.strip().lower() in {"1", "true", "yes", "y", "tak", "on"}


def parse_decimal(value: str | None, default: Decimal) -> Decimal:
    if value is None or value.strip() == "":
        return default
    try:
        return Decimal(value.strip())
    except InvalidOperation:
        return default
