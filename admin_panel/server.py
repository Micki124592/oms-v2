from __future__ import annotations

import argparse
import json
import mimetypes
import secrets
import threading
import time
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

from . import catalog
from .herdr import Herdr, HerdrError
from .store import Store
from oms.config import existing_data

ROOT = Path(__file__).resolve().parents[1]
STATIC = Path(__file__).with_name('static')


class Panel:
    def __init__(self, root=ROOT, bridge=None, state_dir=None):
        self.root = root
        self.herdr = bridge or Herdr(root)
        self.store = Store((state_dir or existing_data('admin-panel', workspace=root)) / 'panel.sqlite3')
        self.sessions = {}
        self.session_lock = threading.Lock()
        self.cached_services = []
        self.checked_at = 0
        self.probe_lock = threading.Lock()

    def session(self, token):
        with self.session_lock:
            value = self.sessions.get(token)
            return value if value and value['expires'] > time.time() else None

    def new_session(self):
        with self.session_lock:
            self.sessions = {k: v for k, v in self.sessions.items() if v['expires'] > time.time()}
            if len(self.sessions) >= 128:
                self.sessions.pop(next(iter(self.sessions)))
            token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
            self.sessions[token] = {'csrf': csrf, 'expires': time.time() + 8 * 3600}
            return token, csrf

    def state(self, refresh=False):
        with self.probe_lock:
            if refresh or time.time() - self.checked_at > 30:
                self.cached_services = catalog.services()
                self.checked_at = time.time()
        return {'modules': catalog.modules(self.root), 'services': self.cached_services,
                'checkedAt': datetime.fromtimestamp(self.checked_at, timezone.utc).isoformat(),
                'herdr': self.herdr.status(), **self.store.state()}


def handler_for(panel):
    class Handler(BaseHTTPRequestHandler):
        server_version = 'OMS'

        def log_message(self, *args):
            pass  # Never log terminal input, cookies, or task bodies.

        def respond(self, status, body, kind='application/json; charset=utf-8', cookie=None):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', kind)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://imge.pl https://*.allegroimg.com; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            if cookie:
                self.send_header('Set-Cookie', cookie)
            self.end_headers()
            self.wfile.write(body)

        def guard(self, mutate=False):
            host = self.headers.get('Host', '')
            if host not in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}'):
                self.respond(403, {'message': 'Panel jest dostępny tylko lokalnie.'})
                return None
            cookie = SimpleCookie()
            try:
                cookie.load(self.headers.get('Cookie', ''))
            except Exception:
                pass
            token = cookie.get('oms-admin')
            session = panel.session(token.value if token else '')
            if mutate:
                origin = self.headers.get('Origin')
                if self.headers.get('Sec-Fetch-Site') == 'cross-site' or (origin and origin != 'http://' + host):
                    self.respond(403, {'message': 'Odrzucono żądanie z innej strony.'})
                    return None
                if not session or not secrets.compare_digest(self.headers.get('X-CSRF-Token', ''), session['csrf']):
                    self.respond(403, {'message': 'Odśwież panel przed wykonaniem operacji.'})
                    return None
            return session or {}

        def do_GET(self):
            session = self.guard()
            if session is None:
                return
            parsed = urlsplit(self.path)
            path = parsed.path
            try:
                if path == '/':
                    token, csrf = panel.new_session()
                    html = (STATIC / 'index.html').read_text(encoding='utf-8').replace('__CSRF__', csrf)
                    html = html.replace('__MARGINS_VIEW__', (STATIC / 'margins.fragment.html').read_text(encoding='utf-8'))
                    self.respond(200, html.encode('utf-8'), 'text/html; charset=utf-8',
                                 f'oms-admin={token}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800')
                elif path in ('/app.js', '/style.css', '/landscape.svg', '/margins.js', '/margins.css'):
                    asset = STATIC / path[1:]
                    self.respond(200, asset.read_bytes(), mimetypes.guess_type(asset.name)[0] + '; charset=utf-8')
                elif path.startswith('/api/'):
                    if not session:
                        return self.respond(401, {'message': 'Otwórz panel w przeglądarce.'})
                    if path == '/api/margins':
                        data_path = existing_data('admin-panel', 'margins', 'current.json', workspace=panel.root)
                        if not data_path.is_file():
                            return self.respond(404, {'message': 'Nie zaimportowano danych panelu marż.'})
                        self.respond(200, data_path.read_bytes())
                    elif path == '/api/state':
                        self.respond(200, panel.state())
                    elif path == '/api/herdr':
                        self.respond(200, panel.herdr.status())
                    elif path == '/api/terminal':
                        pane = parse_qs(parsed.query).get('pane', [''])[0]
                        self.respond(200, {'output': panel.herdr.read(pane), 'pane': pane})
                    else:
                        self.respond(404, {'message': 'Nie znaleziono widoku.'})
                else:
                    self.respond(404, {'message': 'Nie znaleziono pliku.'})
            except (ValueError, HerdrError) as exc:
                self.respond(400, {'message': str(exc)})
            except Exception:
                self.respond(500, {'message': 'Nie udało się odczytać stanu panelu.'})

        def do_POST(self):
            if self.guard(mutate=True) is None:
                return
            try:
                size = int(self.headers.get('Content-Length', '0'))
                if not 0 <= size <= 24000:
                    return self.respond(413, {'message': 'Za duże żądanie.'})
                body = json.loads(self.rfile.read(size) or '{}')
                if not isinstance(body, dict):
                    raise ValueError('Nieprawidłowe dane.')
                path = urlsplit(self.path).path
                result = {'ok': True}
                if path == '/api/refresh':
                    result = panel.state(refresh=True)
                elif path == '/api/herdr/start':
                    result = panel.herdr.start()
                    panel.store.activity('Uruchomiono serwer Herdr w sesji OMS.')
                elif path == '/api/herdr/workspace':
                    result = panel.herdr.create_workspace(str(body.get('label', 'OMS')))
                    panel.store.activity('Utworzono przestrzeń roboczą Herdr.')
                elif path == '/api/herdr/input':
                    result = panel.herdr.send(str(body.get('pane', '')), str(body.get('text', '')), body.get('submit') is True)
                    panel.store.activity('Przekazano wejście do terminala Herdr.')
                elif path == '/api/herdr/key':
                    result = panel.herdr.key(str(body.get('pane', '')), str(body.get('key', '')))
                    panel.store.activity('Przekazano klawisz sterujący do terminala.')
                elif path == '/api/herdr/codex':
                    result = panel.herdr.start_codex(str(body.get('pane', '')), str(body.get('name', 'oms')))
                    panel.store.activity('Uruchomiono Codex w wybranym terminalu.')
                elif path == '/api/tasks':
                    panel.store.task(str(body.get('title', '')))
                elif path == '/api/tasks/status':
                    panel.store.move_task(int(body.get('id', 0)), str(body.get('status', '')))
                else:
                    return self.respond(404, {'message': 'Nieznana operacja.'})
                self.respond(200, result)
            except (ValueError, HerdrError) as exc:
                self.respond(400, {'message': str(exc)})
            except Exception:
                self.respond(500, {'message': 'Operacja nie powiodła się. Odśwież stan przed ponowieniem.'})
    return Handler


def main():
    parser = argparse.ArgumentParser(description='Lokalny panel administracyjny OMS')
    parser.add_argument('--port', type=int, default=8798)
    args = parser.parse_args()
    panel = Panel()
    server = ThreadingHTTPServer(('127.0.0.1', args.port), handler_for(panel))
    print(f'OMS Control: http://127.0.0.1:{server.server_port}/', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()

