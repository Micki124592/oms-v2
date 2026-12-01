import http.cookiejar
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from admin_panel.herdr import Herdr
from admin_panel.server import Panel, handler_for


class FakeHerdr:
    def __init__(self):
        self.calls = []

    def status(self):
        return {'state': 'online', 'session': 'oms-admin', 'snapshot': {'version': 'test', 'panes': [], 'workspaces': []}}

    def send(self, pane, text, submit):
        self.calls.append((pane, text, submit))
        return {'ok': True}

    def read(self, pane):
        return '<script>alert(1)</script>'


class PanelTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.bridge = FakeHerdr()
        self.panel = Panel(self.root, self.bridge, self.root / 'state')
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), handler_for(self.panel))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f'http://127.0.0.1:{self.server.server_port}'
        self.cookies = http.cookiejar.CookieJar()
        self.client = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(self.cookies))
        with self.client.open(self.url) as response:
            self.page = response.read().decode()
            self.assertIn("frame-ancestors 'none'", response.headers['Content-Security-Policy'])
        self.csrf = self.page.split('name="csrf-token" content="')[1].split('"')[0]

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.temp.cleanup()

    def post(self, path, body, **headers):
        request = urllib.request.Request(self.url + path, data=json.dumps(body).encode(),
            headers={'Content-Type': 'application/json', 'X-CSRF-Token': self.csrf, **headers})
        return self.client.open(request)

    def test_state_no_credentials_and_local_tasks_persist(self):
        with patch('admin_panel.catalog.services', return_value=[]):
            with self.client.open(self.url + '/api/state') as response:
                data = json.load(response)
        self.assertEqual(data['herdr']['session'], 'oms-admin')
        self.assertEqual(len(data['modules']), 10)
        self.assertFalse({'baselinker','fakturownia'} & {m['id'] for m in data['modules']})
        self.assertNotIn('csrf', str(data).lower())
        with self.post('/api/tasks', {'title': 'Sprawdzić oferty onoplus'}):
            pass
        task = self.panel.store.state()['tasks'][0]
        with self.post('/api/tasks/status', {'id': task['id'], 'status': 'done'}):
            pass
        self.assertEqual(self.panel.store.state()['tasks'][0]['status'], 'done')
        self.assertEqual(self.bridge.calls, [])

    def test_csrf_and_origin_are_required(self):
        for headers in ({'X-CSRF-Token': 'wrong'}, {'Origin': 'https://evil.example'}, {'Sec-Fetch-Site': 'cross-site'}):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.post('/api/herdr/input', {'pane': 'w1:p1', 'text': 'test'}, **headers)
            self.assertEqual(caught.exception.code, 403)
        self.assertEqual(self.bridge.calls, [])

    def test_host_and_private_files_are_rejected(self):
        request = urllib.request.Request(self.url + '/api/state', headers={'Host': 'evil.example'})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.client.open(request)
        self.assertEqual(caught.exception.code, 403)
        for path in ('/.env', '/data/admin-panel/panel.sqlite3', '/../.env'):
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.client.open(self.url + path)
            self.assertEqual(caught.exception.code, 404)

    def test_terminal_input_preserves_explicit_target_and_submit(self):
        with self.post('/api/herdr/input', {'pane': 'w7:p9', 'text': 'hello', 'submit': False}):
            pass
        self.assertEqual(self.bridge.calls, [('w7:p9', 'hello', False)])
        self.assertNotIn('hello', str(self.panel.store.state()['activity']))

    def test_no_session_cannot_read_api(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(self.url + '/api/state')
        self.assertEqual(caught.exception.code, 401)

    def test_embedded_margins_and_authenticated_data(self):
        self.assertIn('id="marginsView"', self.page)
        self.assertIn('data-view="margins"', self.page)
        self.assertNotIn('__MARGINS_VIEW__', self.page)
        self.assertNotIn('onoplus-marze-ofert.alightsugar65.chatgpt.site', self.page)
        directory = self.root / 'data/admin-panel/margins'
        directory.mkdir(parents=True)
        (directory / 'current.json').write_text('{"offers":[],"purchase_basis":"nexo-explicit-pair-v1"}')
        with self.client.open(self.url + '/api/margins') as response:
            self.assertEqual(json.load(response)['purchase_basis'], 'nexo-explicit-pair-v1')
        anonymous = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with self.assertRaises(urllib.error.HTTPError) as caught:
            anonymous.open(self.url + '/api/margins')
        self.assertEqual(caught.exception.code, 401)


class HerdrTests(unittest.TestCase):
    def test_cli_scoped_to_named_session_and_no_bypass(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            h = Herdr(root)
            h.binary.parent.mkdir(parents=True)
            h.binary.touch()
            class Result:
                returncode = 0
                stdout = '{"ok":true,"result":{"panes":[]}}'
            with patch('admin_panel.herdr.subprocess.run', return_value=Result()) as run:
                h.run('pane', 'list')
            self.assertEqual(run.call_args.args[0][1:5], ['--session', 'oms-admin', 'pane', 'list'])
            env = h.environment()
            self.assertNotIn('OPENAI_API_KEY', env)
            self.assertNotIn('HERDR_PANE_ID', env)

    def test_pane_validation_never_falls_back_to_focused(self):
        h = Herdr(Path.cwd())
        with patch.object(h, 'run', return_value={'panes': [{'pane_id': 'w1:p1'}]}):
            self.assertEqual(h.pane('w1:p1'), 'w1:p1')
            with self.assertRaises(ValueError):
                h.pane('w2:p1')
            with self.assertRaises(ValueError):
                h.send('w1:p1', 'first\nsecond', True)


if __name__ == '__main__':
    unittest.main()
