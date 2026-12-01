from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import csv
import json
from pathlib import Path
import time
from typing import Any, Iterable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
import uuid

from .http_client import ApiError


EMPIK_IMPORT_COLUMNS = [
    "sku",
    "product-id",
    "product-id-type",
    "price",
    "quantity",
    "state",
    "update-delete",
    "leadtime-to-ship",
    "logistic-class",
]


@dataclass(frozen=True)
class EmpikOffer:
    shop_sku: str
    product_id: str
    product_id_type: str
    price: Decimal
    quantity: int
    state_code: str
    raw: dict[str, Any]


@dataclass(frozen=True)
class EmpikUpdate:
    empik_sku: str
    product_id: str
    product_id_type: str
    price: Decimal
    quantity: int
    state_code: str = "11"
    leadtime_to_ship: str = ""
    logistic_class: str = ""


@dataclass(frozen=True)
class EmpikDelete:
    empik_sku: str
    product_id: str = ""
    product_id_type: str = ""


class EmpikClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        timeout: int = 60,
        max_retries: int = 5,
        retry_delay: float = 2.0,
        page_pause: float = 0.25,
    ):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.page_pause = page_pause

    def request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        json_body: Any | None = None,
        headers: dict[str, str] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        if query:
            clean = {key: value for key, value in query.items() if value not in (None, "")}
            if clean:
                url = f"{url}?{urlencode(clean, doseq=True)}"

        body = None
        request_headers = {
            "Authorization": self.api_key,
            "Accept": "application/json",
        }
        if headers:
            request_headers.update(headers)
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            request_headers["Content-Type"] = "application/json"

        for attempt in range(self.max_retries + 1):
            request = Request(url, data=body, headers=request_headers, method=method.upper())
            try:
                with urlopen(request, timeout=self.timeout) as response:
                    text = response.read().decode("utf-8", errors="replace")
                break
            except HTTPError as exc:
                text = exc.read().decode("utf-8", errors="replace")
                if exc.code == 429 and attempt < self.max_retries:
                    time.sleep(self.retry_after_seconds(exc, attempt))
                    continue
                raise ApiError(f"Empik/Mirakl HTTP {exc.code}", status=exc.code, body=text) from exc
            except URLError as exc:
                raise ApiError(f"Blad polaczenia z Empik/Mirakl: {exc.reason}") from exc

        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    def list_offers(
        self,
        *,
        max_results: int = 100,
        offset: int = 0,
        sku: str | None = None,
        shop_id: str | None = None,
    ) -> dict[str, Any]:
        query = {"max": max_results, "offset": offset, "sku": sku, "shop_id": shop_id}
        data = self.request("GET", "/offers", query=query)
        return data if isinstance(data, dict) else {}

    def iter_offers(self, *, page_size: int = 100, shop_id: str | None = None) -> Iterable[EmpikOffer]:
        offset = 0
        while True:
            payload = self.list_offers(max_results=page_size, offset=offset, shop_id=shop_id)
            rows = payload.get("offers") if isinstance(payload, dict) else []
            if not isinstance(rows, list) or not rows:
                break
            for row in rows:
                if isinstance(row, dict):
                    yield empik_offer_from_row(row)
            if len(rows) < page_size:
                break
            offset += page_size
            if self.page_pause > 0:
                time.sleep(self.page_pause)

    def retry_after_seconds(self, exc: HTTPError, attempt: int) -> float:
        retry_after = exc.headers.get("Retry-After")
        if retry_after:
            try:
                return max(float(retry_after), self.retry_delay)
            except ValueError:
                pass
        return self.retry_delay * (attempt + 1)

    def get_offer(self, offer_id_or_sku: str) -> dict[str, Any]:
        data = self.request("GET", f"/offers/{offer_id_or_sku}")
        return data if isinstance(data, dict) else {}

    def get_import_status(self, import_id: str) -> dict[str, Any]:
        data = self.request("GET", f"/offers/imports/{import_id}")
        return data if isinstance(data, dict) else {}

    def update_offers_json(
        self,
        updates: list[dict[str, Any]],
        *,
        shop_id: str | None = None,
    ) -> dict[str, Any]:
        query = {"shop_id": shop_id}
        data = self.request("POST", "/offers", query=query, json_body={"offers": updates})
        return data if isinstance(data, dict) else {}

    def import_offers_csv(
        self,
        csv_path: Path,
        *,
        import_mode: str = "NORMAL",
        shop_id: str | None = None,
    ) -> dict[str, Any]:
        fields = {"import_mode": import_mode}
        if shop_id:
            fields["shop_id"] = shop_id
        body, content_type = build_multipart_body(csv_path, fields)
        request = Request(
            f"{self.base_url}/offers/imports",
            data=body,
            headers={
                "Authorization": self.api_key,
                "Accept": "application/json",
                "Content-Type": content_type,
            },
            method="POST",
        )
        try:
            with urlopen(request, timeout=self.timeout) as response:
                text = response.read().decode("utf-8", errors="replace")
        except HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            raise ApiError(f"Empik/Mirakl import HTTP {exc.code}", status=exc.code, body=text) from exc
        except URLError as exc:
            raise ApiError(f"Blad polaczenia z Empik/Mirakl import: {exc.reason}") from exc
        return json.loads(text) if text else {}


def empik_offer_from_row(row: dict[str, Any]) -> EmpikOffer:
    reference_value, reference_type = product_reference_from_row(row)
    product_id = (
        row.get("product_id")
        or row.get("product-id")
        or row.get("product-id-value")
        or reference_value
        or row.get("product_sku")
        or ""
    )
    product_id_type = (
        row.get("product_id_type")
        or row.get("product_id_type_code")
        or row.get("product-id-type")
        or reference_type
        or ("SHOP_SKU" if row.get("product_sku") else "")
    )
    return EmpikOffer(
        shop_sku=str(row.get("shop_sku") or row.get("sku") or row.get("offer_sku") or "").strip(),
        product_id=str(product_id).strip(),
        product_id_type=str(product_id_type).strip(),
        price=decimal_from_any(row.get("price") or row.get("total_price") or "0"),
        quantity=int(decimal_from_any(row.get("quantity") or "0")),
        state_code=str(row.get("state_code") or row.get("state") or "11").strip(),
        raw=row,
    )


def product_reference_from_row(row: dict[str, Any]) -> tuple[str, str]:
    references = row.get("product_references")
    if not isinstance(references, list):
        return "", ""

    fallback: tuple[str, str] = ("", "")
    for reference in references:
        if not isinstance(reference, dict):
            continue
        value = str(reference.get("reference") or "").strip()
        kind = str(reference.get("reference_type") or "").strip().upper()
        if not value or not kind:
            continue
        if kind in {"EAN", "ISBN"}:
            return value, kind
        if not fallback[0]:
            fallback = (value, kind)
    return fallback


def load_offers_csv(path: Path) -> list[EmpikOffer]:
    if not path.exists():
        raise FileNotFoundError(f"Brak pliku ofert Empik: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [empik_offer_from_row(row) for row in csv.DictReader(handle)]


def write_offers_csv(path: Path, offers: Iterable[EmpikOffer]) -> int:
    fieldnames = ["shop_sku", "product_id", "product_id_type", "price", "quantity", "state_code"]
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for offer in offers:
            writer.writerow(
                {
                    "shop_sku": offer.shop_sku,
                    "product_id": offer.product_id,
                    "product_id_type": offer.product_id_type,
                    "price": str(offer.price),
                    "quantity": offer.quantity,
                    "state_code": offer.state_code,
                }
            )
            count += 1
    return count


def write_import_csv(path: Path, updates: Iterable[EmpikUpdate]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=EMPIK_IMPORT_COLUMNS, delimiter=";")
        writer.writeheader()
        for update in updates:
            row = {
                "sku": update.empik_sku,
                "product-id": update.product_id,
                "product-id-type": update.product_id_type,
                "price": str(update.price),
                "quantity": str(update.quantity),
                "state": update.state_code,
                "update-delete": "update",
                "leadtime-to-ship": update.leadtime_to_ship,
                "logistic-class": update.logistic_class,
            }
            writer.writerow(row)
            count += 1
    return count


def write_delete_csv(path: Path, deletes: Iterable[EmpikDelete]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=EMPIK_IMPORT_COLUMNS, delimiter=";")
        writer.writeheader()
        for delete in deletes:
            writer.writerow(
                {
                    "sku": delete.empik_sku,
                    "product-id": delete.product_id,
                    "product-id-type": delete.product_id_type,
                    "price": "",
                    "quantity": "",
                    "state": "",
                    "update-delete": "delete",
                    "leadtime-to-ship": "",
                    "logistic-class": "",
                }
            )
            count += 1
    return count


def build_multipart_body(csv_path: Path, fields: dict[str, str]) -> tuple[bytes, str]:
    boundary = f"----codex-empik-{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for key, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(f'Content-Disposition: form-data; name="{key}"\r\n\r\n'.encode("utf-8"))
        chunks.append(str(value).encode("utf-8"))
        chunks.append(b"\r\n")

    chunks.append(f"--{boundary}\r\n".encode("utf-8"))
    chunks.append(
        (
            f'Content-Disposition: form-data; name="file"; filename="{csv_path.name}"\r\n'
            "Content-Type: text/csv; charset=utf-8\r\n\r\n"
        ).encode("utf-8")
    )
    chunks.append(csv_path.read_bytes())
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def decimal_from_any(value: Any) -> Decimal:
    if value in (None, ""):
        return Decimal("0")
    return Decimal(str(value)).quantize(Decimal("0.01"))
