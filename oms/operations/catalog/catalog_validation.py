"""Local product validation; image probes never forward marketplace credentials."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation
import html
from html.parser import HTMLParser
import ipaddress
import re
import socket
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener

from .catalog import CatalogSchema


def valid_gtin(value: str) -> bool:
    if not re.fullmatch(r"(?:[0-9]{8}|[0-9]{12}|[0-9]{13}|[0-9]{14})", value):
        return False
    total = sum(int(n) * (3 if i % 2 == 0 else 1) for i, n in enumerate(reversed(value[:-1])))
    return (10 - total % 10) % 10 == int(value[-1])


def public_url(value: str, *, resolve: bool = False) -> None:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Wymagany publiczny adres HTTP/HTTPS bez loginu i hasła")
    if parsed.port not in {None, 80, 443}:
        raise ValueError("Niedozwolony port obrazu")
    host = parsed.hostname.rstrip(".")
    if host.lower() == "localhost" or "." not in host:
        raise ValueError("Adres lokalny jest niedozwolony")
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        addresses = []
        if resolve:
            addresses = [ipaddress.ip_address(v[4][0]) for v in socket.getaddrinfo(host, parsed.port or 443, type=socket.SOCK_STREAM)]
    if any(not value.is_global for value in addresses):
        raise ValueError("Adres musi wskazywać publiczny serwer")


class PublicRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        public_url(newurl, resolve=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def check_media(value: str, *, image: bool = True) -> None:
    public_url(value, resolve=True)
    opener = build_opener(PublicRedirects())
    with opener.open(Request(value, method="HEAD", headers={"User-Agent": "OMS-v2-Empik/0.1"}), timeout=15) as response:
        if image and not response.headers.get("Content-Type", "").lower().startswith("image/"):
            raise ValueError("Adres nie zwraca obrazu (Content-Type)")


def plain_text(value: str) -> str:
    return html.unescape(re.sub(r"<[^>]*>", " ", value)).strip()


class DescriptionMedia(HTMLParser):
    def __init__(self):
        super().__init__()
        self.images = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag in {"script", "iframe", "object", "embed", "form"} or any(k.lower().startswith("on") for k in attributes):
            raise ValueError("Opis zawiera niedozwolony aktywny HTML")
        if tag == "a" and attributes.get("href"):
            raise ValueError("Usuń hiperłącza z opisu produktu")
        if tag == "img":
            self.images.append(attributes.get("src") or "")

    handle_startendtag = handle_starttag


def normalize_attributes(product: dict, schema: CatalogSchema, *, check_images: bool = False) -> tuple[dict, list[str], list[str]]:
    errors, warnings, out = [], [], {}
    category = str(product.get("category_code") or "")
    try:
        attrs = schema.attributes(category)
    except ValueError as exc:
        return {}, [str(exc)], []
    if any(v.get("parent_code") == category for v in schema.categories.values()):
        errors.append("Wybierz końcową kategorię Empik")
    if product.get("reviewed") is not True:
        errors.append("Dane wymagają sprawdzenia: ustaw reviewed=true po weryfikacji")
    values = product.get("attributes")
    if not isinstance(values, dict):
        return {}, errors + ["attributes musi być obiektem JSON"], []
    unknown = sorted(set(values) - set(attrs))
    if unknown:
        errors.append("Nieznane atrybuty w kategorii: " + ", ".join(unknown))
    for code, attr in attrs.items():
        raw = values.get(code, "")
        role_types = {r.get("type") for r in attr.get("roles", [])}
        if "CATEGORY" in role_types:
            if raw and str(raw) != category:
                errors.append(f"{code}: kategoria niezgodna z category_code")
            raw = category
        required = attr.get("required") or attr.get("requirement_level") == "REQUIRED"
        if raw is None or raw == "" or raw == []:
            if required:
                errors.append(f"{code}: brak pola wymaganego ({attr.get('label', '')})")
            continue
        try:
            typ = attr.get("type")
            if typ == "LIST_MULTIPLE_VALUES":
                parts = raw if isinstance(raw, list) else str(raw).split("|")
                value = "|".join(schema.resolve_value(attr, v) for v in parts)
            elif typ == "LIST":
                value = schema.resolve_value(attr, raw)
            else:
                if isinstance(raw, (dict, list, bool)):
                    raise ValueError("Oczekiwana pojedyncza wartość")
                value = str(raw).strip()
            if typ in {"INTEGER", "DECIMAL"}:
                number = Decimal(value)
                if not number.is_finite() or (typ == "INTEGER" and number != number.to_integral_value()):
                    raise ValueError("Nieprawidłowa liczba")
            elif typ == "DATE":
                date.fromisoformat(value)
            elif typ == "MEDIA":
                public_url(value)
                parameters = {v["name"]: v["value"] for v in attr.get("type_parameters") or []}
                if check_images:
                    check_media(value, image=parameters.get("TYPE") == "IMAGE")
                else:
                    warnings.append(f"{code}: dostępność adresu nie została sprawdzona")
            elif typ not in {"TEXT", "LONG_TEXT", "LIST", "LIST_MULTIPLE_VALUES"}:
                raise ValueError(f"Nieobsługiwany typ: {typ}")
            for rule in re.split(r",(?=[A-Z_]+\|)", attr.get("validations") or ""):
                if not rule:
                    continue
                name, arg = rule.split("|", 1)
                arg = arg.strip('"')
                if name == "MAX_LENGTH" and len(value) > int(arg):
                    raise ValueError(f"Przekroczona długość {arg}")
                if name == "MIN_LENGTH" and len(value) < int(arg):
                    raise ValueError(f"Minimalna długość {arg}")
                if name in {"MIN", "MAX"}:
                    n, bound = Decimal(value), Decimal(arg)
                    if (name == "MIN" and n < bound) or (name == "MAX" and n > bound):
                        raise ValueError(f"Wartość poza zakresem {name} {arg}")
                if name == "FORBIDDEN_WORDS":
                    text = plain_text(value).casefold()
                    if any(word.strip().casefold() in text for word in arg.split(",") if word.strip()):
                        raise ValueError("Treść zawiera frazę niedozwoloną przez schemat Empik")
                if name not in {"MAX_LENGTH", "MIN_LENGTH", "MIN", "MAX", "FORBIDDEN_WORDS"}:
                    raise ValueError(f"Nieobsługiwana reguła: {name}")
            if "TITLE" in role_types and len(value) > 200:
                raise ValueError("Tytuł przekracza 200 znaków wskazane w opisie pola Empik")
            if "DESCRIPTION" in role_types and len(plain_text(value)) < 200:
                raise ValueError("Opis powinien zawierać co najmniej 200 znaków treści")
            if "DESCRIPTION" in role_types:
                parser = DescriptionMedia()
                parser.feed(value)
                for image in set(parser.images):
                    public_url(image)
                    if check_images:
                        check_media(image)
                    else:
                        warnings.append(f"{code}: nie sprawdzono dostępności zdjęcia w opisie")
            out[code] = value
        except (ValueError, InvalidOperation, OSError) as exc:
            errors.append(f"{code}: {exc}")
    # EAN is optional in schema for approved exceptions. This workflow requires a real GTIN.
    if not valid_gtin(out.get("EAN", "")):
        errors.append("EAN: brak lub niepoprawny kod GTIN z cyfrą kontrolną")
    return out, errors, warnings
