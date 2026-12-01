from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path
from oms.config import existing_data


class HerdrError(RuntimeError):
    pass


class Herdr:
    """CLI bridge scoped to a dedicated session; never uses the focused session."""

    session = 'oms-admin'

    def __init__(self, root: Path):
        self.root = root.resolve()
        self.state = existing_data('admin-panel', workspace=self.root)
        self.binary = self.state / 'runtime/herdr/herdr.exe'
        self.lock = threading.RLock()
        self.process = None

    def environment(self):
        env = dict(os.environ)
        for name in list(env):
            if name.startswith(('HERDR_', 'CODEX_')):
                env.pop(name, None)
        for name in ('OPENAI_API_KEY', 'CODEX_API_KEY', 'CODEX_ACCESS_TOKEN'):
            env.pop(name, None)
        env['CODEX_HOME'] = str(Path.home() / '.codex')
        env['HERDR_CONFIG_PATH'] = str(self.state / 'herdr/config.toml')
        env['APPDATA'] = str(self.state / 'herdr/appdata')
        env['LOCALAPPDATA'] = str(self.state / 'herdr/localappdata')
        env['PATH'] = str(self.binary.parent) + os.pathsep + env.get('PATH', '')
        return env

    def run(self, *args, timeout=12):
        if not self.binary.is_file():
            raise HerdrError('Brak Herdr. Uruchom instalator admin_panel/install_herdr.py.')
        try:
            result = subprocess.run([str(self.binary), '--session', self.session, *args],
                cwd=self.root, env=self.environment(), capture_output=True, text=True,
                encoding='utf-8', errors='replace', timeout=timeout,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        except (OSError, subprocess.TimeoutExpired):
            raise HerdrError('Herdr nie odpowiedział. Sprawdź lokalny serwer.') from None
        if result.returncode:
            # Raw subprocess errors can contain user terminal content; keep them local.
            raise HerdrError('Polecenie Herdr nie powiodło się. Odśwież sesję i sprawdź terminal.')
        try:
            payload = json.loads(result.stdout)
        except ValueError:
            return result.stdout
        if isinstance(payload, dict) and payload.get('ok') is False:
            raise HerdrError('Herdr odrzucił operację. Odśwież stan sesji.')
        return payload.get('result', payload) if isinstance(payload, dict) else payload

    def snapshot(self):
        result = self.run('api', 'snapshot')
        if not isinstance(result, dict):
            raise HerdrError('Nieobsługiwany format odpowiedzi Herdr.')
        return result.get('snapshot', result)

    def status(self):
        if not self.binary.is_file():
            return {'state': 'missing', 'session': self.session, 'message': 'Herdr nie jest zainstalowany.', 'workspaces': []}
        try:
            snapshot = self.snapshot()
            return {'state': 'online', 'session': self.session, 'snapshot': snapshot}
        except HerdrError:
            return {'state': 'offline', 'session': self.session, 'message': 'Serwer Herdr jest zatrzymany.', 'workspaces': []}

    def start(self):
        with self.lock:
            if self.status()['state'] == 'online':
                return self.status()
            directory = self.state / 'herdr'
            directory.mkdir(parents=True, exist_ok=True)
            for name in ('appdata', 'localappdata'):
                (directory / name).mkdir(exist_ok=True)
            config = directory / 'config.toml'
            if not config.exists():
                config.write_text('[terminal]\ndefault_shell = "powershell.exe"\n[session]\nresume_agents_on_restore = false\n', encoding='utf-8')
            if not self.binary.is_file():
                raise HerdrError('Najpierw zainstaluj Herdr.')
            with (directory / 'server.log').open('ab') as stream:
                self.process = subprocess.Popen([str(self.binary), '--session', self.session, 'server'],
                    cwd=self.root, env=self.environment(), stdin=subprocess.DEVNULL,
                    stdout=stream, stderr=stream,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            for _ in range(40):
                if self.status()['state'] == 'online':
                    return self.status()
                if self.process.poll() is not None:
                    break
                time.sleep(.2)
            raise HerdrError('Nie udało się uruchomić Herdr. Sprawdź data/admin-panel/herdr/server.log.')

    def pane(self, pane_id):
        # Validate existence in this exact named session, then preserve the opaque ID.
        panes = self.run('pane', 'list')
        def walk(value):
            if isinstance(value, dict):
                yield value
                for child in value.values():
                    yield from walk(child)
            elif isinstance(value, list):
                for child in value:
                    yield from walk(child)
        if not any(p.get('pane_id') == pane_id or p.get('id') == pane_id for p in walk(panes)):
            raise ValueError('Terminal nie istnieje w sesji OMS.')
        return pane_id

    def create_workspace(self, label):
        label = label.strip()
        if not label or len(label) > 70 or any(ord(c) < 32 for c in label):
            raise ValueError('Podaj nazwę sesji od 1 do 70 znaków.')
        with self.lock:
            self.start()
            return self.run('workspace', 'create', '--cwd', str(self.root), '--label', label, '--no-focus')

    def read(self, pane_id):
        self.pane(pane_id)
        output = self.run('pane', 'read', pane_id, '--source', 'recent', '--lines', '160', '--format', 'text')
        return output

    def send(self, pane_id, text, submit=False):
        if not text or len(text) > 16000 or any(c in text for c in ('\x00', '\x1b')):
            raise ValueError('Wpisz tekst do 16000 znaków, bez kodów sterujących.')
        # Newlines in a shell may execute multiple commands; use explicit submit
        # only for a single line, or send a draft to an already running agent.
        if submit and ('\n' in text or '\r' in text):
            raise ValueError('Wyślij pojedynczą linię; tekst wieloliniowy można wkleić jako szkic.')
        with self.lock:
            self.pane(pane_id)
            result = self.run('pane', 'send-text', pane_id, text)
            if submit:
                result = self.run('pane', 'send-keys', pane_id, 'enter')
            return result

    def key(self, pane_id, key):
        if key not in ('enter', 'ctrl+c', 'esc'):
            raise ValueError('Nieobsługiwany klawisz.')
        with self.lock:
            self.pane(pane_id)
            return self.run('pane', 'send-keys', pane_id, key)

    def start_codex(self, pane_id, name):
        if not re.fullmatch(r'[a-z][a-z0-9_-]{0,31}', name):
            raise ValueError('Nazwa agenta: małe litery, cyfry, _ i -, do 32 znaków.')
        self.pane(pane_id)
        if not shutil.which('codex', path=self.environment()['PATH']):
            raise HerdrError('Codex CLI nie jest dostępny w PATH.')
        # Keep normal CLI approval/sandbox settings. No automatic task or bypass.
        return self.run('agent', 'start', name, '--kind', 'codex', '--pane', pane_id,
                        '--timeout', '30000', timeout=40)
