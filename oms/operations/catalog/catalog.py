"""Empik product catalogue transport and local schema cache."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .empik import EmpikClient, build_multipart_body
from .http_client import ApiError


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def save_json(path: Path, value, *, compact: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=None if compact else 2) + "\n", encoding="utf-8")
    temp.replace(path)


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def import_token(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Nieprawidłowy identyfikator importu")
    return value


class CatalogClient:
    REPORTS = {"errors": "error_report", "added": "new_product_report",
               "transformation": "transformation_error_report", "transformed": "transformed_file"}

    def __init__(self, client: EmpikClient, shop_id: str = ""):
        self.client = client
        self.shop_id = shop_id

    def refresh_schema(self, directory: Path, category: str | None = None) -> dict:
        # Collect first: a failed request must not mix cache generations.
        data = {}
        for name, endpoint in [("hierarchies", "/hierarchies"),
                               ("attributes", "/products/attributes")]:
            value = self.client.request("GET", endpoint)
            if not isinstance(value, dict) or not isinstance(value.get(name), list):
                raise ValueError(f"Nieprawidłowa odpowiedź schematu: {name}")
            data[name] = value[name]
        data["values_lists"] = []
        if category:
            attrs = CatalogSchema(data).attributes(category)
            data["attributes"] = list(attrs.values())
            data["scope"] = [category]
            for code in sorted({str(a["values_list"]) for a in attrs.values() if a.get("values_list")}):
                value = self.client.request("GET", "/values_lists", query={"code": code})
                if not isinstance(value, dict) or not isinstance(value.get("values_lists"), list):
                    raise ValueError(f"Nieprawidłowy słownik {code}")
                matches = [v for v in value["values_lists"] if str(v.get("code")) == code]
                if len(matches) != 1:
                    raise ValueError(f"Brak jednoznacznego słownika {code}")
                data["values_lists"].extend(matches)
        else:
            value = self.client.request("GET", "/values_lists")
            if not isinstance(value, dict) or not isinstance(value.get("values_lists"), list):
                raise ValueError("Nieprawidłowa odpowiedź słowników")
            data["values_lists"] = value["values_lists"]
        data["fetched_at"] = utc_now()
        data["api_base_url"] = self.client.base_url
        save_json(directory / "schema.json", data, compact=True)
        return data

    def find_products(self, ean: str) -> list[dict]:
        value = self.client.request("GET", "/products", query={"product_references": f"EAN|{ean}"})
        if not isinstance(value, dict) or not isinstance(value.get("products"), list):
            raise ValueError("Nieprawidłowa odpowiedź wyszukania produktu; nie można uznać go za nieistniejący")
        rows = value["products"]
        if any(not isinstance(p, dict) or str(p.get("product_id")) != ean or p.get("product_id_type") != "EAN" for p in rows):
            raise ValueError("Wyniki katalogu nie potwierdzają zapytanego EAN")
        return rows

    def import_products(self, path: Path) -> dict:
        body, content_type = build_multipart_body(path, {"operator_format": "true"})
        url = self.client.base_url + "/products/imports"
        if self.shop_id:
            url += "?" + urlencode({"shop_id": self.shop_id})
        req = Request(url, data=body, method="POST", headers={
            "Authorization": self.client.api_key, "Accept": "application/json", "Content-Type": content_type,
        })
        # Deliberately no retries: a timeout may follow a successful submission.
        try:
            with urlopen(req, timeout=self.client.timeout) as response:
                value = json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            raise ApiError(f"Import produktów: HTTP {exc.code}", status=exc.code) from exc
        except (URLError, TimeoutError) as exc:
            raise ApiError("Nieznany wynik wysyłki produktów. Sprawdź importy w Empik przed ponowieniem.") from exc
        if not isinstance(value, dict) or not value.get("import_id"):
            raise ApiError("Odpowiedź bez import_id; sprawdź importy w Empik przed ponowieniem")
        return value

    def status(self, import_id: str) -> dict:
        value = self.client.request("GET", f"/products/imports/{import_token(import_id)}",
                                    query={"shop_id": self.shop_id})
        if not isinstance(value, dict):
            raise ValueError("Nieprawidłowy status importu produktów")
        return value

    def download_report(self, import_id: str, kind: str, output: Path) -> None:
        endpoint = f"/products/imports/{import_token(import_id)}/{self.REPORTS[kind]}"
        url = self.client.base_url + endpoint
        if self.shop_id:
            url += "?" + urlencode({"shop_id": self.shop_id})
        req = Request(url, headers={"Authorization": self.client.api_key, "Accept": "text/csv,application/octet-stream"})
        try:
            with urlopen(req, timeout=self.client.timeout) as response:
                raw = response.read()
                if "json" in response.headers.get("Content-Type", ""):
                    raise ValueError("API zwróciło JSON zamiast pliku raportu")
        except HTTPError as exc:
            raise ApiError(f"Raport produktów: HTTP {exc.code}", status=exc.code) from exc
        except URLError as exc:
            raise ApiError("Nie udało się pobrać raportu produktów") from exc
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(raw)


class CatalogSchema:
    def __init__(self, data: dict):
        self.data = data
        self.categories = {str(v["code"]): v for v in data["hierarchies"]}
        self.value_lists = {str(v["code"]): v.get("values", []) for v in data["values_lists"]}

    def require_fresh(self, api_base_url: str, max_hours: int = 24) -> None:
        stamp = datetime.fromisoformat(self.data.get("fetched_at", ""))
        if stamp.tzinfo is None:
            raise ValueError("Schemat nie zawiera strefy czasowej; pobierz go ponownie")
        age = (datetime.now(timezone.utc) - stamp).total_seconds()
        if age < -300 or age > max_hours * 3600 or self.data.get("api_base_url") != api_base_url:
            raise ValueError("Odśwież schemat poleceniem catalog-schema przed wysyłką")

    def ancestors(self, category: str) -> list[str]:
        if category not in self.categories:
            raise ValueError(f"Nieznana kategoria Empik: {category}")
        path, seen = [], set()
        while category:
            if category in seen or category not in self.categories:
                raise ValueError("Nieprawidłowe drzewo kategorii")
            seen.add(category)
            path.insert(0, category)
            category = self.categories[category].get("parent_code") or ""
        return [""] + path

    def attributes(self, category: str) -> dict[str, dict]:
        if self.data.get("scope") and category not in self.data["scope"]:
            raise ValueError("Schemat nie obejmuje tej kategorii; pobierz jej schemat osobno")
        inherited = {}
        for level in self.ancestors(category):
            for attr in self.data["attributes"]:
                if (attr.get("hierarchy_code") or "") == level:
                    inherited[str(attr["code"])] = attr
        return inherited

    def resolve_value(self, attr: dict, value) -> str:
        choices = self.value_lists.get(str(attr.get("values_list")), [])
        value = str(value).strip()
        # Operator-format import uses value codes, never assumed numeric VATs or brands.
        if any(str(v["code"]) == value for v in choices):
            return value
        matches = [str(v["code"]) for v in choices if str(v.get("label", "")).casefold() == value.casefold()]
        if len(matches) == 1:
            return matches[0]
        raise ValueError("Wartość nie występuje jednoznacznie w słowniku Empik")
