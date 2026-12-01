from __future__ import annotations

import concurrent.futures
import time
import urllib.error
import urllib.request
from pathlib import Path

MODULES = [
    ('allegro', 'Allegro', 'oms/integrations/allegro', 'docs/maps/integrations/allegro.md', 'AL', '#ff946b', 'Oferty i konta Allegro'),
    ('sellasist', 'Sellasist · ono-plus', 'oms/integrations/sellasist', 'docs/maps/integrations/sellasist.md', 'SA', '#a394ff', 'Produkty, zestawy i powiązania · tylko ono-plus.sellasist.pl'),
    ('empik', 'EmpikPlace', 'oms/integrations/empik', 'docs/maps/integrations/empik.md', 'EM', '#f5ca68', 'Katalog, mapowania i importy'),
    ('aliexpress', 'AliExpress', 'oms/integrations/aliexpress', 'docs/maps/integrations/aliexpress.md', 'AE', '#ff858e', 'Synchronizacja ofert, cen i stanów'),
    ('emag', 'eMAG', 'oms/integrations/emag', 'docs/maps/integrations/emag.md', 'eM', '#8ab9ff', 'Rynki RO / BG / HU'),
    ('erli', 'ERLI', 'oms/integrations/erli', 'docs/maps/integrations/erli.md', 'ER', '#fc9fce', 'Integracja marketplace'),
    ('mediaexpert', 'Media Expert', 'oms/integrations/mediaexpert', 'docs/maps/integrations/mediaexpert.md', 'ME', '#ead77e', 'Oferty i katalog partnera'),
    ('vonhalsky', 'InPost von Halsky', 'oms/integrations/vonhalsky', 'docs/maps/integrations/vonhalsky.md', 'IP', '#b5d99c', 'Osobna integracja API'),
    ('chatwoot', 'Chatwoot', 'oms/integrations/chatwoot', 'docs/maps/integrations/chatwoot.md', 'CW', '#89ccf5', 'Wiadomości i obsługa klientów'),
    ('temu', 'Temu', 'oms/integrations/temu', 'docs/maps/integrations/temu.md', 'TE', '#ffc18a', 'Odczyt SKU i sprawdzanie autoryzacji sklepu EU'),
]

SERVICES = [
    ('chat', 'Asystent OMS', 'http://127.0.0.1:8795/', 'Czat Codex i narzędzia OMS'),
    ('cockpit', 'Kokpit programów', 'http://127.0.0.1:8788/', 'Lokalny launcher programów'),
    ('invoices', 'Faktury eMAG', 'http://127.0.0.1:8766/', 'Przekazywanie dokumentów'),
    ('mapping', 'Sellasist → AliExpress', 'http://127.0.0.1:8765/', 'Mapowania, ceny i stany'),
    ('reports', 'Raporty pracy', 'http://127.0.0.1:8792/', 'Raporty operacyjne'),
]


def modules(root: Path):
    return [{'id': i, 'name': name, 'module': module, 'document': doc, 'initials': initials,
             'color': color, 'description': description, 'available': (root / module).is_dir(),
             'connection': 'not_checked', 'note': 'Dostępność modułu nie potwierdza połączenia API.'}
            for i, name, module, doc, initials, color, description in MODULES]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def probe(service):
    ident, name, url, description = service
    started = time.monotonic()
    status = None
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect()).open(url, timeout=1.5) as response:
            status = response.status
    except urllib.error.HTTPError as exc:
        status = exc.code
    except (OSError, urllib.error.URLError):
        pass
    return {'id': ident, 'name': name, 'url': url, 'description': description,
            'online': status is not None and status < 500, 'httpStatus': status,
            'latencyMs': round((time.monotonic() - started) * 1000)}


def services():
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        return list(pool.map(probe, SERVICES))
