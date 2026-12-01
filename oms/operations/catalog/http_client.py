from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


@dataclass
class HttpResponse:
    status: int
    data: Any
    text: str


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, body: str | None = None):
        super().__init__(message)
        self.status = status
        self.body = body


class JsonHttpClient:
    def __init__(self, timeout: int = 60):
        self.timeout = timeout

    def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        query: dict[str, Any] | None = None,
        json_body: Any | None = None,
    ) -> HttpResponse:
        if query:
            separator = "&" if "?" in url else "?"
            url = f"{url}{separator}{urlencode(query, doseq=True)}"

        body = None
        request_headers = {"Accept": "application/json"}
        if headers:
            request_headers.update(headers)
        if json_body is not None:
            body = json.dumps(json_body, ensure_ascii=False).encode("utf-8")
            request_headers["Content-Type"] = "application/json"

        request = Request(url, data=body, headers=request_headers, method=method.upper())
        try:
            with urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
                text = raw.decode("utf-8", errors="replace")
                return HttpResponse(response.status, self._decode_json(text), text)
        except HTTPError as exc:
            text = exc.read().decode("utf-8", errors="replace")
            raise ApiError(
                f"HTTP {exc.code} dla {method.upper()} {url}",
                status=exc.code,
                body=text,
            ) from exc
        except URLError as exc:
            raise ApiError(f"Blad polaczenia z {url}: {exc.reason}") from exc

    @staticmethod
    def _decode_json(text: str) -> Any:
        if not text:
            return None
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text
