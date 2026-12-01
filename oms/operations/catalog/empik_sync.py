from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

from .empik import EmpikDelete, EmpikOffer, EmpikUpdate
from .empik_mapping import EmpikMappingTable
from .sellasist import SellasistSku


@dataclass(frozen=True)
class EmpikSyncPlan:
    updates: list[EmpikUpdate]
    skipped_without_mapping: list[EmpikOffer]
    skipped_without_sellasist: list[EmpikOffer]
    skipped_without_product_id: list[EmpikOffer]
    skipped_without_price: list[EmpikOffer]


@dataclass(frozen=True)
class EmpikDeletePlan:
    keep: list[EmpikOffer]
    deletes: list[EmpikDelete]


def build_empik_sync_plan(
    offers: Iterable[EmpikOffer],
    sellasist_skus: Iterable[SellasistSku],
    mapping: EmpikMappingTable,
    *,
    default_product_id_type: str = "EAN",
    default_state_code: str = "11",
    default_leadtime_to_ship: str = "",
    default_logistic_class: str = "",
) -> EmpikSyncPlan:
    skus_by_identity = {sku.identity: sku for sku in sellasist_skus}
    skus_by_symbol = {sku.symbol: sku for sku in sellasist_skus if sku.symbol}
    updates: list[EmpikUpdate] = []
    skipped_without_mapping: list[EmpikOffer] = []
    skipped_without_sellasist: list[EmpikOffer] = []
    skipped_without_product_id: list[EmpikOffer] = []
    skipped_without_price: list[EmpikOffer] = []

    for offer in offers:
        mapped = mapping.find_by_sku(offer.shop_sku)
        if not mapped:
            mapped = mapping.by_symbol.get(offer.shop_sku)
        if not mapped:
            skipped_without_mapping.append(offer)
            continue

        sku = skus_by_identity.get(mapped.identity_key or "") or skus_by_symbol.get(
            mapped.sellasist_symbol
        )
        if not sku:
            skipped_without_sellasist.append(offer)
            continue

        price = (sku.price * mapped.price_multiplier + mapped.price_offset).quantize(
            Decimal("0.01")
        )
        if price <= 0:
            skipped_without_price.append(offer)
            continue

        product_id = mapped.product_id or offer.product_id or sku.ean or sku.catalog_number
        if not product_id:
            skipped_without_product_id.append(offer)
            continue

        product_id_type = mapped.product_id_type or offer.product_id_type or default_product_id_type
        updates.append(
            EmpikUpdate(
                empik_sku=mapped.empik_sku or offer.shop_sku or sku.symbol,
                product_id=product_id,
                product_id_type=product_id_type,
                price=price,
                quantity=sku.quantity,
                state_code=offer.state_code or default_state_code,
                leadtime_to_ship=default_leadtime_to_ship,
                logistic_class=default_logistic_class,
            )
        )

    return EmpikSyncPlan(
        updates=updates,
        skipped_without_mapping=skipped_without_mapping,
        skipped_without_sellasist=skipped_without_sellasist,
        skipped_without_product_id=skipped_without_product_id,
        skipped_without_price=skipped_without_price,
    )


def build_empik_delete_unmapped_plan(
    offers: Iterable[EmpikOffer],
    mapping: EmpikMappingTable,
) -> EmpikDeletePlan:
    keep: list[EmpikOffer] = []
    deletes: list[EmpikDelete] = []

    for offer in offers:
        if mapping.find_by_sku(offer.shop_sku):
            keep.append(offer)
            continue
        deletes.append(
            EmpikDelete(
                empik_sku=offer.shop_sku,
                product_id=offer.product_id,
                product_id_type=offer.product_id_type,
            )
        )

    return EmpikDeletePlan(keep=keep, deletes=deletes)
