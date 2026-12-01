"""Catalogue commands, intentionally separate from offer synchronisation."""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from .catalog import CatalogClient, CatalogSchema, load_json, save_json, utc_now
from .catalog_mapping import product_draft
from .catalog_workflow import build_import, load_schema, plan_products, product_rows, record_status, submit_import
from .empik import EmpikClient, EmpikUpdate, write_import_csv
from .sellasist import SellasistClient, choose_price, int_or_zero


def add_parsers(subparsers) -> None:
    p = subparsers.add_parser("catalog-schema", help="Pobiera aktualne kategorie, atrybuty i słowniki Empik")
    p.add_argument("--schema-dir", type=Path, default=Path("data/catalog"))
    p.add_argument("--category", help="Zapisuje wymagania wskazanej kategorii")
    p = subparsers.add_parser("catalog-export-source", help="Przygotowuje szkic produktów z pełnych danych Sellasist")
    p.add_argument("--product-id", type=int, required=True, action="append")
    p.add_argument("--category", required=True)
    p.add_argument("--schema-dir", type=Path, default=Path("data/catalog"))
    p.add_argument("--output", type=Path, default=Path("data/catalog/products.json"))
    for name, help_text in [("catalog-plan", "Kontroluje kompletność danych bez wysyłki"),
                            ("catalog-build-import", "Buduje sprawdzony CSV produktów oraz manifest")]:
        p = subparsers.add_parser(name, help=help_text)
        p.add_argument("--input", type=Path, required=True)
        p.add_argument("--schema-dir", type=Path, default=Path("data/catalog"))
        p.add_argument("--offline", action="store_true", help="Pomija wyszukiwanie produktu w API; wysyłka i tak sprawdzi katalog")
        p.add_argument("--check-images", action="store_true", help="Sprawdza publiczną dostępność obrazów i dokumentów")
        p.add_argument("--output", type=Path, default=Path("data/catalog/plan.json" if name == "catalog-plan" else "data/catalog/products.csv"))
    p = subparsers.add_parser("catalog-import", help="Podgląd wysyłki P41; wysyła tylko z --apply")
    p.add_argument("--file", type=Path, required=True)
    p.add_argument("--apply", action="store_true")
    p.add_argument("--history-dir", type=Path, default=Path("data/catalog/imports"))
    p = subparsers.add_parser("catalog-import-status", help="Pobiera status importu P42; nie potwierdza aktywności oferty")
    p.add_argument("--import-id", required=True)
    p.add_argument("--history-dir", type=Path, default=Path("data/catalog/imports"))
    p = subparsers.add_parser("catalog-import-report", help="Pobiera plik raportu produktów lub transformacji")
    p.add_argument("--import-id", required=True)
    p.add_argument("--kind", choices=CatalogClient.REPORTS, default="errors")
    p.add_argument("--output", type=Path, required=True)
    p = subparsers.add_parser("catalog-build-offers", help="Przygotowuje oferty dla wybranych produktów obecnych już w katalogu")
    p.add_argument("--input", type=Path, required=True)
    p.add_argument("--output", type=Path, default=Path("data/catalog/new_offers.csv"))


def client_from_settings(settings) -> CatalogClient:
    settings.require_empik()
    return CatalogClient(EmpikClient(settings.empik_api_base_url, settings.empik_api_key), settings.empik_shop_id)


def print_plan(plan: dict) -> None:
    print(f"Gotowe: {plan['ready']}/{plan['total']}. Nic nie wysłano.")
    for item in plan["items"]:
        for error in item["errors"]:
            print(f"  Wiersz {item['row']}: {error}")
        for warning in item["warnings"]:
            print(f"  Uwaga, wiersz {item['row']}: {warning}")


def build_new_offers(settings, products: list[dict], catalog: CatalogClient, sellasist: SellasistClient) -> list[EmpikUpdate]:
    from .catalog_validation import valid_gtin
    updates, seen_sku, seen_ean = [], set(), set()
    for product in products:
        if product.get("reviewed") is not True:
            raise ValueError("Sprawdź wariant i tożsamość produktu; wymagane reviewed=true")
        ean = str(product.get("attributes", {}).get("EAN", ""))
        if not valid_gtin(ean) or ean in seen_ean:
            raise ValueError("Nieprawidłowy lub powtórzony EAN w nowych ofertach")
        found = catalog.find_products(ean)
        if len(found) != 1:
            raise ValueError(f"EAN {ean}: wymagany dokładnie jeden produkt dostępny w katalogu")
        source = sellasist.get_product(int(product["sellasist_id"]))
        if str(source.get("ean") or "") != ean:
            raise ValueError("EAN w Sellasist różni się od sprawdzonego produktu; warianty wymagają osobnego mapowania")
        sku = str(source.get("symbol") or source.get("catalog_number") or ean)
        price = choose_price(source, {}, settings.empik_price_source).quantize(Decimal("0.01"))
        quantity = int_or_zero(source.get("quantity"))
        if settings.empik_stock_max is not None:
            quantity = min(quantity, settings.empik_stock_max)
        if not price.is_finite() or price <= 0 or quantity < 0 or sku in seen_sku:
            raise ValueError("Nieprawidłowa cena, ilość lub powtórzone SKU oferty")
        seen_sku.add(sku)
        seen_ean.add(ean)
        updates.append(EmpikUpdate(sku, ean, "EAN", price, quantity,
                                  state_code=settings.empik_default_state_code,
                                  leadtime_to_ship=settings.empik_default_leadtime_to_ship,
                                  logistic_class=settings.empik_default_logistic_class))
    return updates


def run(args, settings) -> int:
    command = args.command
    if command == "catalog-schema":
        schema = CatalogSchema(client_from_settings(settings).refresh_schema(args.schema_dir, args.category))
        if args.category:
            attrs = schema.attributes(args.category)
            save_json(args.schema_dir / "category.json", {
                "category": schema.categories[args.category], "attributes": list(attrs.values()),
                "value_lists_counts": {v.get("values_list"): len(schema.value_lists.get(v.get("values_list"), []))
                                for v in attrs.values() if v.get("values_list")},
            })
        print(f"Zapisano schemat: {len(schema.categories)} kategorii, {len(schema.data['attributes'])} atrybutów")
    elif command == "catalog-export-source":
        schema = load_schema(args.schema_dir)
        settings.require_sellasist()
        sellasist = SellasistClient(settings.sellasist_api_base_url, settings.sellasist_api_key)
        if len(set(args.product_id)) != len(args.product_id) or any(v <= 0 for v in args.product_id):
            raise ValueError("Wybierz różne dodatnie ID produktów Sellasist")
        if args.output.exists():
            raise ValueError("Plik szkicu już istnieje; wybierz nową nazwę, aby zachować ręczne uzupełnienia")
        products = [product_draft(sellasist.get_product(pid), args.category, schema) for pid in args.product_id]
        save_json(args.output, {"version": 1, "exported_at": utc_now(), "products": products})
        print(f"Zapisano {len(products)} szkiców do {args.output}; wymagają uzupełnienia i sprawdzenia")
    elif command in {"catalog-plan", "catalog-build-import"}:
        catalog = None if args.offline else client_from_settings(settings)
        if command == "catalog-plan":
            if args.output.resolve() == args.input.resolve():
                raise ValueError("Raport nie może zastąpić źródła")
            plan = plan_products(product_rows(args.input), load_schema(args.schema_dir), catalog, check_images=args.check_images)
            save_json(args.output, plan)
        else:
            plan = build_import(args.input, args.output, args.schema_dir, catalog, check_images=args.check_images)
        print_plan(plan)
        return 0 if plan["ready"] == plan["total"] else 2
    elif command == "catalog-import":
        value = submit_import(args.file, client_from_settings(settings) if args.apply else None,
                              args.history_dir, apply=args.apply)
        if not args.apply:
            print(f"Podgląd: {value['rows']} produktów. Nic nie wysłano. Wysyłka wymaga --apply.")
        else:
            print(f"Przesłano plik; import_id={value['import_id']}. Oczekuje na przetworzenie i weryfikację katalogu.")
    elif command == "catalog-import-status":
        value = record_status(client_from_settings(settings), args.import_id, args.history_dir)
        import json
        print(json.dumps(value, ensure_ascii=False, indent=2))
    elif command == "catalog-import-report":
        client_from_settings(settings).download_report(args.import_id, args.kind, args.output)
        print(f"Zapisano raport: {args.output}")
    elif command == "catalog-build-offers":
        if args.output.resolve() == args.input.resolve():
            raise ValueError("Import ofert nie może zastąpić źródła")
        settings.require_sellasist()
        updates = build_new_offers(settings, product_rows(args.input), client_from_settings(settings),
                                   SellasistClient(settings.sellasist_api_base_url, settings.sellasist_api_key))
        write_import_csv(args.output, updates)
        print(f"Przygotowano {len(updates)} ofert w {args.output}. Nic nie wysłano.")
    else:
        raise ValueError("Nieznane polecenie katalogowe")
    return 0
