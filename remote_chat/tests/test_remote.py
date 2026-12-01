import asyncio
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from remote_chat.app import create_app
from remote_chat.client import CodexClient


FAKE = Path(__file__).with_name('fake_server.py')


def adapter(tmp_path):
    return CodexClient(tmp_path, [sys.executable, str(FAKE)])


def test_auth_csrf_host_logout_and_chat(tmp_path):
    app = create_app(adapter(tmp_path), tmp_path / 'auth')
    with TestClient(app, base_url='http://127.0.0.1') as http:
        assert http.get('/api/state').status_code == 401
        assert http.get('/api/events').status_code == 401
        assert http.get('/app.js').status_code == 200  # redirected to login
        assert http.get('/api/state', headers={'host': 'evil.test'}).status_code == 400
        assert http.post('/api/session/login', json={'username': 'admin', 'password': 'bad'}).status_code == 401
        assert http.post('/api/session/login', headers={'origin': 'https://evil.test'}, json={'username': 'admin', 'password': 'admin'}).status_code == 403
        result = http.post('/api/session/login', json={'username': 'admin', 'password': 'admin'})
        assert result.status_code == 200
        assert 'HttpOnly' in result.headers['set-cookie']
        state = http.get('/api/state').json()
        assert state['serverRunning'] and state['workspace'] == str(tmp_path)
        assert http.post('/api/chat', json={'text': 'test'}).status_code == 403
        headers = {'x-csrf-token': state['csrfToken']}
        assert http.post('/api/settings', headers=headers, json={'model': 'fixture', 'effort': 'medium'}).status_code == 200
        assert http.post('/api/chat', headers=headers, json={'text': 'test'}).status_code == 200
        assert http.get('/api/state').json()['messages'][-1]['text'] == 'CODEX_OK'
        assert http.post('/api/session/logout', headers=headers).status_code == 200
        assert http.get('/api/state').status_code == 401
    saved = json.loads((tmp_path / 'auth/login.json').read_text())
    assert saved['hash'] != 'admin' and 'password' not in saved


def test_login_rate_limit(tmp_path):
    with TestClient(create_app(adapter(tmp_path), tmp_path / 'auth'), base_url='http://127.0.0.1') as http:
        for _ in range(5):
            assert http.post('/api/session/login', json={'username': 'admin', 'password': 'bad'}).status_code == 401
        assert http.post('/api/session/login', json={'username': 'admin', 'password': 'admin'}).status_code == 429


def test_protocol_history_and_approvals(tmp_path):
    async def scenario():
        client = adapter(tmp_path)
        sent = []
        try:
            await client.start()
            await client.selection('fixture', 'medium')
            await client.send('test')
            await client.send('MCP')
            assert not client.approvals
            thread = client.state.data['threadId']
            await client.restart()
            assert client.state.data['threadId'] == thread
            assert client.state.data['messages'][-1]['text'] == 'CODEX_OK'
            client.approvals['77'] = {'id': 77, 'method': 'item/commandExecution/requestApproval'}
            async def capture(message):
                sent.append(message)
            client._write = capture
            await client.resolve_approval('77', False)
            assert sent == [{'id': 77, 'result': {'decision': 'decline'}}]
            assert not client.approvals
            assert client.thread_params()['cwd'] == str(tmp_path)
            assert client.thread_params()['sandbox'] == 'read-only'
        finally:
            await client.stop()
    asyncio.run(scenario())


def test_start_preserves_configured_mcp_transport(tmp_path, monkeypatch):
    # A leftover OMS venv must not inject stdio settings into a URL transport.
    python = tmp_path / '.venv-allegro/Scripts/python.exe'
    python.parent.mkdir(parents=True)
    python.touch()
    monkeypatch.setattr('remote_chat.client.discover_codex', lambda: sys.executable)
    spawn = asyncio.create_subprocess_exec
    commands = []

    async def fake_spawn(*args, **kwargs):
        commands.append(args)
        return await spawn(sys.executable, str(FAKE), **kwargs)

    monkeypatch.setattr(asyncio, 'create_subprocess_exec', fake_spawn)

    async def scenario():
        client = CodexClient(tmp_path)
        try:
            await client.start()
            assert client.ready and client.account
            assert not any('mcp_servers.' in arg for arg in commands[0])
        finally:
            await client.stop()

    asyncio.run(scenario())
