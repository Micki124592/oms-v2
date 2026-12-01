from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from pydantic import BaseModel, Field

from .client import CodexClient, PanelError

ROOT = Path(__file__).resolve().parents[1]
from oms.config import existing_data
DATA = existing_data('remote-chat')
STATIC = Path(__file__).with_name('static')


class Message(BaseModel):
    text: str = Field(min_length=1, max_length=32000)


class Selection(BaseModel):
    model: str = Field(min_length=1, max_length=150)
    effort: str = Field(min_length=1, max_length=30)


class Login(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=500)


class Approval(BaseModel):
    id: str
    accept: bool
    content: dict | None = None
    answers: dict[str, list[str]] | None = None


def create_app(client=None, data_dir=DATA):
    data_dir.mkdir(parents=True, exist_ok=True)
    credentials = data_dir / 'login.json'
    if not credentials.exists():
        salt = secrets.token_hex(32)
        credentials.write_text(json.dumps({'username': 'admin', 'salt': salt,
            'hash': hashlib.pbkdf2_hmac('sha256', b'admin', bytes.fromhex(salt), 300000).hex()}))
    login = json.loads(credentials.read_text())
    client = client or CodexClient(ROOT)
    sessions = {}
    failures = deque(maxlen=100)
    subscribers = set()

    def publish(kind, payload):
        for queue in tuple(subscribers):
            if queue.full():
                while not queue.empty():
                    queue.get_nowait()
                queue.put_nowait(('state', {}))
            else:
                queue.put_nowait((kind, payload))

    client.event_sink = publish

    @asynccontextmanager
    async def lifespan(app):
        try:
            await client.start()
        except PanelError:
            pass
        yield
        await client.stop()

    app = FastAPI(title='OMS · Chat', lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.codex = client

    @app.middleware('http')
    async def security(request, call_next):
        host = request.url.hostname
        public_file = data_dir / 'public-url.txt'
        allowed = {'localhost', '127.0.0.1', 'testserver'}
        if public_file.exists():
            allowed.add(urlparse(public_file.read_text().strip()).hostname)
        if host not in allowed:
            return JSONResponse({'message': 'Nieznany adres panelu.'}, 400)
        if request.method not in {'GET', 'HEAD'}:
            origin = request.headers.get('origin')
            if request.headers.get('sec-fetch-site') == 'cross-site' or (origin and origin != f'{request.url.scheme}://{request.url.netloc}'):
                return JSONResponse({'message': 'Odrzucono żądanie z innej strony.'}, 403)
            try:
                size = int(request.headers.get('content-length', '0') or '0')
            except ValueError:
                size = 150001
            if size > 150000:
                return JSONResponse({'message': 'Za duże żądanie.'}, 413)
        token = request.cookies.get('oms-session', '')
        session = sessions.get(token)
        if session and session['expires'] < time.time():
            sessions.pop(token, None)
            session = None
        public = request.url.path in {'/login', '/api/session/login', '/style.css', '/login.js'}
        if not public and not session:
            if request.url.path.startswith('/api/'):
                return JSONResponse({'message': 'Zaloguj się do panelu.'}, 401)
            return RedirectResponse('/login', 303)
        if session and request.method not in {'GET', 'HEAD'} and request.url.path != '/api/session/login':
            if not secrets.compare_digest(request.headers.get('x-csrf-token', ''), session['csrf']):
                return JSONResponse({'message': 'Odśwież stronę.'}, 403)
        request.state.session = session
        response = await call_next(request)
        response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
            'X-Frame-Options': 'DENY', 'Referrer-Policy': 'no-referrer',
            'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"})
        return response

    @app.exception_handler(PanelError)
    async def panel_error(request, error):
        return JSONResponse({'message': str(error)}, error.status)

    @app.get('/login', response_class=HTMLResponse)
    async def login_page():
        return (STATIC / 'login.html').read_text(encoding='utf-8')

    @app.get('/', response_class=HTMLResponse)
    async def index():
        return (STATIC / 'index.html').read_text(encoding='utf-8')

    @app.get('/style.css')
    async def css():
        return HTMLResponse((STATIC / 'style.css').read_text(), media_type='text/css')

    @app.get('/app.js')
    async def js():
        return HTMLResponse((STATIC / 'app.js').read_text(encoding='utf-8'), media_type='application/javascript')

    @app.get('/approvals.js')
    async def approvals_js():
        return HTMLResponse((STATIC / 'approvals.js').read_text(encoding='utf-8'), media_type='application/javascript')

    @app.get('/login.js')
    async def login_js():
        return HTMLResponse((STATIC / 'login.js').read_text(encoding='utf-8'), media_type='application/javascript')

    @app.post('/api/session/login')
    async def sign_in(body: Login, request: Request):
        now = time.time()
        while failures and failures[0] < now - 60:
            failures.popleft()
        if len(failures) >= 5:
            return JSONResponse({'message': 'Zbyt wiele prób. Spróbuj za minutę.'}, 429)
        password_hash = hashlib.pbkdf2_hmac('sha256', body.password.encode(), bytes.fromhex(login['salt']), 300000).hex()
        if not (secrets.compare_digest(body.username.encode(), login['username'].encode()) and secrets.compare_digest(password_hash, login['hash'])):
            failures.append(now)
            return JSONResponse({'message': 'Nieprawidłowy login lub hasło.'}, 401)
        token = secrets.token_urlsafe(48)
        sessions[token] = {'expires': now + 8 * 3600, 'csrf': secrets.token_urlsafe(32)}
        response = JSONResponse({'ok': True})
        response.set_cookie('oms-session', token, max_age=8 * 3600, httponly=True, samesite='strict', secure=request.url.scheme == 'https')
        return response

    @app.post('/api/session/logout')
    async def sign_out(request: Request):
        sessions.pop(request.cookies.get('oms-session'), None)
        response = JSONResponse({'ok': True})
        response.delete_cookie('oms-session')
        return response

    @app.get('/api/state')
    async def state(request: Request):
        return client.status() | {'csrfToken': request.state.session['csrf']}

    @app.get('/api/events')
    async def events(request: Request):
        queue = asyncio.Queue(maxsize=256)
        subscribers.add(queue)
        async def generate():
            try:
                yield 'event: state\ndata: {}\n\n'
                while not await request.is_disconnected():
                    if request.state.session['expires'] < time.time() or request.cookies.get('oms-session') not in sessions:
                        break
                    try:
                        kind, payload = await asyncio.wait_for(queue.get(), 15)
                        yield f'event: {kind}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n'
                    except TimeoutError:
                        yield ': keepalive\n\n'
            finally:
                subscribers.discard(queue)
        return StreamingResponse(generate(), media_type='text/event-stream', headers={'X-Accel-Buffering': 'no'})

    @app.post('/api/chat')
    async def chat(body: Message):
        if not body.text.strip():
            raise PanelError('Wpisz wiadomość.', 422)
        return await client.send(body.text.strip())

    @app.post('/api/thread/new')
    async def new_thread():
        await client.new_thread()
        return {'ok': True}

    @app.post('/api/settings')
    async def settings(body: Selection):
        await client.selection(body.model, body.effort)
        return {'ok': True}

    @app.post('/api/approval')
    async def approval(body: Approval):
        await client.resolve_approval(body.id, body.accept, body.content, body.answers)
        return {'ok': True}

    @app.post('/api/interrupt')
    async def interrupt():
        await client.interrupt()
        return {'ok': True}

    @app.post('/api/restart')
    async def restart():
        await client.restart()
        return {'ok': True}

    return app


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(create_app(), host='127.0.0.1', port=int(os.environ.get('OMS_CHAT_PORT', '8795')),
                proxy_headers=True, forwarded_allow_ips='127.0.0.1', access_log=False)
