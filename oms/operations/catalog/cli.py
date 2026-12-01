from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path
import sys
from oms.settings import Settings
from .empik import EmpikClient, load_offers_csv, write_delete_csv, write_import_csv, write_offers_csv
from .empik_mapping import EmpikMappingTable, write_empik_mapping_template_from_offers
from .empik_sync import EmpikDeletePlan, EmpikSyncPlan, build_empik_delete_unmapped_plan, build_empik_sync_plan
from .http_client import ApiError
from .sellasist import SellasistClient
from . import catalog_cli
_STOCK_MAX_NOT_SET = object()

def main(argv: list[str] | None=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        settings = Settings.from_env()
        if args.command and args.command.startswith('catalog-'):
            return catalog_cli.run(args, settings)
        if args.command == 'check-sellasist':
            return check_sellasist(settings)
        if args.command == 'check-empik':
            return check_empik(settings)
        if args.command == 'export-empik-offers':
            return export_empik_offers(settings, args.output, args.limit)
        if args.command == 'empik-export-mapping-template':
            return empik_export_mapping_template(settings, args.output, args.offers, args.limit_offers, args.limit_sellasist)
        if args.command == 'empik-plan':
            return empik_plan(settings, args.offers, args.limit_offers, args.limit_sellasist)
        if args.command == 'empik-build-import':
            return empik_build_import(settings, args.output, args.offers, args.limit_offers, args.limit_sellasist)
        if args.command == 'empik-build-delete-unmapped':
            return empik_build_delete_unmapped(settings, args.output, args.offers, args.limit_offers)
        if args.command == 'empik-import-offers':
            return empik_import_offers(settings, args.file, apply=args.apply)
        if args.command == 'empik-import-status':
            return empik_import_status(settings, args.import_id)
    except (ApiError, ValueError, OSError) as exc:
        print(f'BLAD: {exc}', file=sys.stderr)
        if isinstance(exc, ApiError) and exc.body:
            print(exc.body[:2000], file=sys.stderr)
        return 1
    parser.print_help()
    return 1

def build_parser():
    parser = argparse.ArgumentParser(prog='oms catalog', description='EmpikPlace / Sellasist - OMS')
    subparsers = parser.add_subparsers(dest='command')
    catalog_cli.add_parsers(subparsers)
    subparsers.add_parser('check-sellasist', help='Sprawdza odczyt Sellasist.')
    subparsers.add_parser('check-empik', help='Sprawdza polaczenie z EmpikPlace/Mirakl i pokazuje probke ofert.')
    empik_export_parser = subparsers.add_parser('export-empik-offers', help='Eksportuje aktualne oferty EmpikPlace/Mirakl do CSV.')
    empik_export_parser.add_argument('--output', type=Path, default=Path('data/empik_offers.csv'), help='Sciezka CSV z ofertami Empik.')
    empik_export_parser.add_argument('--limit', type=int, default=None, help='Opcjonalny limit ofert do pobrania.')
    empik_mapping_parser = subparsers.add_parser('empik-export-mapping-template', help='Tworzy CSV z mapowaniem ofert Empik -> Sellasist.')
    empik_mapping_parser.add_argument('--output', type=Path, default=None, help='Sciezka CSV, domyslnie EMPIK_MAPPING_FILE z .env.')
    empik_mapping_parser.add_argument('--limit', type=int, default=None, dest='limit_sellasist', help='Alias dla --limit-sellasist.')
    empik_mapping_parser.add_argument('--offers', type=Path, default=None, help='Opcjonalny CSV ofert Empik; bez tego program pobiera oferty z API.')
    empik_mapping_parser.add_argument('--limit-offers', type=int, default=None, help='Opcjonalny limit ofert Empik.')
    empik_mapping_parser.add_argument('--limit-sellasist', type=int, default=None, help='Opcjonalny limit SKU pobieranych z Sellasist.')
    empik_plan_parser = subparsers.add_parser('empik-plan', help='Buduje suchy plan aktualizacji EmpikPlace bez wysylania zmian.')
    empik_plan_parser.add_argument('--offers', type=Path, default=None, help='Opcjonalny CSV ofert Empik; bez tego program pobiera oferty z API.')
    empik_plan_parser.add_argument('--limit-offers', type=int, default=None, help='Opcjonalny limit ofert Empik.')
    empik_plan_parser.add_argument('--limit-sellasist', type=int, default=None, help='Opcjonalny limit SKU Sellasist.')
    empik_build_parser = subparsers.add_parser('empik-build-import', help='Buduje plik CSV importu Mirakl OF01 dla cen i stanow Empik.')
    empik_build_parser.add_argument('--output', type=Path, default=None, help='Sciezka CSV importu, domyslnie EMPIK_IMPORT_FILE z .env.')
    empik_build_parser.add_argument('--offers', type=Path, default=None, help='Opcjonalny CSV ofert Empik; bez tego program pobiera oferty z API.')
    empik_build_parser.add_argument('--limit-offers', type=int, default=None, help='Opcjonalny limit ofert Empik.')
    empik_build_parser.add_argument('--limit-sellasist', type=int, default=None, help='Opcjonalny limit SKU Sellasist.')
    empik_import_parser = subparsers.add_parser('empik-import-offers', help='Wysyla gotowy CSV do EmpikPlace/Mirakl. Wymaga --apply.')
    empik_import_parser.add_argument('--file', type=Path, default=None, help='Sciezka CSV importu, domyslnie EMPIK_IMPORT_FILE z .env.')
    empik_import_parser.add_argument('--apply', action='store_true', help='Potwierdza realne wyslanie pliku do EmpikPlace.')
    empik_delete_parser = subparsers.add_parser('empik-build-delete-unmapped', help='Buduje CSV kasujacy oferty Empik, ktore nie maja enabled=true w mapowaniu.')
    empik_delete_parser.add_argument('--output', type=Path, default=Path('data/empik_delete_unmapped.csv'), help='Sciezka CSV kasowania ofert.')
    empik_delete_parser.add_argument('--offers', type=Path, default=Path('data/empik_offers.csv'), help='CSV ofert Empik; domyslnie data/empik_offers.csv.')
    empik_delete_parser.add_argument('--limit-offers', type=int, default=None, help='Opcjonalny limit ofert Empik do testowego planu.')
    empik_status_parser = subparsers.add_parser('empik-import-status', help='Sprawdza status importu ofert EmpikPlace/Mirakl.')
    empik_status_parser.add_argument('--import-id', required=True)
    return parser

def make_sellasist(settings: Settings) -> SellasistClient:
    settings.require_sellasist()
    return SellasistClient(settings.sellasist_api_base_url, settings.sellasist_api_key)

def collect_skus(settings: Settings, limit: int | None=None, *, price_source: str | None=None, stock_max=_STOCK_MAX_NOT_SET):
    client = make_sellasist(settings)
    stock_limit = settings.stock_max if stock_max is _STOCK_MAX_NOT_SET else stock_max
    skus_iter = client.iter_skus(page_size=100, price_source=price_source or settings.price_source, include_archived=settings.include_archived, stock_max=stock_limit)
    skus = []
    for sku in skus_iter:
        skus.append(sku)
        if limit is not None and len(skus) >= limit:
            break
    return skus

def check_sellasist(settings: Settings) -> int:
    client = make_sellasist(settings)
    payload = client.get_products_bulk(limit=1, offset=0)
    print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
    return 0

def make_empik(settings: Settings) -> EmpikClient:
    settings.require_empik()
    return EmpikClient(settings.empik_api_base_url, settings.empik_api_key)

def collect_empik_sellasist_skus(settings: Settings, limit: int | None=None):
    return collect_skus(settings, limit=limit, price_source=settings.empik_price_source, stock_max=settings.empik_stock_max)

def collect_empik_offers(settings: Settings, offers_path: Path | None, limit: int | None):
    if offers_path:
        offers = load_offers_csv(offers_path)
        return offers[:limit] if limit else offers
    client = make_empik(settings)
    offers = []
    for offer in client.iter_offers(page_size=100, shop_id=settings.empik_shop_id or None):
        offers.append(offer)
        if limit is not None and len(offers) >= limit:
            break
    return offers

def build_empik_plan_from_settings(settings: Settings, offers_path: Path | None, limit_offers: int | None, limit_sellasist: int | None) -> tuple[EmpikSyncPlan, int, int]:
    offers = collect_empik_offers(settings, offers_path, limit_offers)
    skus = collect_empik_sellasist_skus(settings, limit=limit_sellasist)
    mapping = EmpikMappingTable.load(settings.empik_mapping_file)
    plan = build_empik_sync_plan(offers, skus, mapping, default_product_id_type=settings.empik_default_product_id_type, default_state_code=settings.empik_default_state_code, default_leadtime_to_ship=settings.empik_default_leadtime_to_ship, default_logistic_class=settings.empik_default_logistic_class)
    return (plan, len(offers), len(skus))

def check_empik(settings: Settings) -> int:
    client = make_empik(settings)
    payload = client.list_offers(max_results=1, offset=0, shop_id=settings.empik_shop_id or None)
    print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
    return 0

def export_empik_offers(settings: Settings, output: Path, limit: int | None) -> int:
    offers = collect_empik_offers(settings, offers_path=None, limit=limit)
    count = write_offers_csv(output, offers)
    print(f'Zapisano {count} ofert Empik do {output}')
    return 0

def empik_export_mapping_template(settings: Settings, output: Path | None, offers_path: Path | None, limit_offers: int | None, limit_sellasist: int | None) -> int:
    path = output or settings.empik_mapping_file
    offers = collect_empik_offers(settings, offers_path, limit_offers)
    skus = collect_empik_sellasist_skus(settings, limit=limit_sellasist)
    count = write_empik_mapping_template_from_offers(path, offers, skus, default_product_id_type=settings.empik_default_product_id_type)
    print(f'Zapisano {count} ofert Empik do mapowania w {path}')
    return 0

def empik_plan(settings: Settings, offers_path: Path | None, limit_offers: int | None, limit_sellasist: int | None) -> int:
    plan, offer_count, sku_count = build_empik_plan_from_settings(settings, offers_path, limit_offers, limit_sellasist)
    print_empik_plan(plan, offer_count, sku_count)
    print('\nDry-run: nic nie wyslano do EmpikPlace.')
    return 0

def empik_build_import(settings: Settings, output: Path | None, offers_path: Path | None, limit_offers: int | None, limit_sellasist: int | None) -> int:
    plan, offer_count, sku_count = build_empik_plan_from_settings(settings, offers_path, limit_offers, limit_sellasist)
    print_empik_plan(plan, offer_count, sku_count)
    output_path = output or settings.empik_import_file
    count = write_import_csv(output_path, plan.updates)
    print(f'\nZapisano {count} aktualizacji do {output_path}')
    return 0

def empik_build_delete_unmapped(settings: Settings, output: Path, offers_path: Path, limit_offers: int | None) -> int:
    offers = collect_empik_offers(settings, offers_path, limit_offers)
    mapping = EmpikMappingTable.load(settings.empik_mapping_file)
    plan = build_empik_delete_unmapped_plan(offers, mapping)
    count = write_delete_csv(output, plan.deletes)
    print_empik_delete_plan(plan, len(offers))
    print(f'\nZapisano {count} ofert do skasowania w {output}')
    print('Nie wyslano importu do EmpikPlace. Do realnego kasowania sluzy empik-import-offers --apply.')
    return 0

def empik_import_offers(settings: Settings, file_path: Path | None, *, apply: bool) -> int:
    path = file_path or settings.empik_import_file
    if not path.exists():
        raise FileNotFoundError(f'Brak pliku importu Empik: {path}')
    if not apply:
        print(f'Dry-run: plik {path} nie zostal wyslany.')
        print('Dodaj --apply, aby wykonac realny import w EmpikPlace/Mirakl.')
        return 0
    client = make_empik(settings)
    result = client.import_offers_csv(path, shop_id=settings.empik_shop_id or None)
    print(json.dumps(result, ensure_ascii=False, indent=2)[:4000])
    return 0

def empik_import_status(settings: Settings, import_id: str) -> int:
    client = make_empik(settings)
    result = client.get_import_status(import_id)
    print(json.dumps(result, ensure_ascii=False, indent=2)[:4000])
    return 0

def print_empik_plan(plan: EmpikSyncPlan, offer_count: int, sku_count: int) -> None:
    print(f'Oferty Empik: {offer_count}')
    print(f'SKU Sellasist: {sku_count}')
    print(f'Gotowe aktualizacje Empik: {len(plan.updates)}')
    print(f'Pominiete bez mapowania: {len(plan.skipped_without_mapping)}')
    print(f'Pominiete bez SKU Sellasist: {len(plan.skipped_without_sellasist)}')
    print(f'Pominiete bez product-id/EAN: {len(plan.skipped_without_product_id)}')
    print(f'Pominiete bez ceny: {len(plan.skipped_without_price)}')
    if plan.updates:
        print('\nPodglad pierwszych aktualizacji:')
        for update in plan.updates[:10]:
            print(f'- {update.empik_sku}: product-id={update.product_id}, type={update.product_id_type}, price={update.price}, qty={update.quantity}')

def print_empik_delete_plan(plan: EmpikDeletePlan, offer_count: int) -> None:
    print(f'Oferty Empik w pliku: {offer_count}')
    print(f'Zostaja zmapowane: {len(plan.keep)}')
    print(f'Do skasowania bez mapowania: {len(plan.deletes)}')
    if plan.deletes:
        print('\nPodglad pierwszych ofert do skasowania:')
        for delete in plan.deletes[:10]:
            print(f'- {delete.empik_sku}: product-id={delete.product_id}, type={delete.product_id_type}')
