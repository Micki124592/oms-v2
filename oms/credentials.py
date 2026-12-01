"""Windows credential vault; separate namespaces for OMS v2."""
import json
import uuid
from pathlib import Path
from oms.config import WORKSPACE, legacy_workspace

SERVICE = "OMS-v2-Allegro-MCP"

class Vault:
    service = SERVICE

    def __init__(self, service=SERVICE):
        import keyring
        from keyring.backends.Windows import WinVaultKeyring
        from filelock import FileLock
        # Explicit Windows backend: no plaintext fallback.
        self.backend = WinVaultKeyring()
        previous = legacy_workspace()
        self.service = service.replace('OMS-v2-', 'OMS-', 1) if previous else service
        if previous:
            name = 'sellasist-ono-plus.lock' if self.service == 'OMS-Sellasist-ono-plus' else 'allegro-mcp.lock'
            lock_path = previous / 'data' / name
        else:
            lock_path = WORKSPACE / 'data' / 'locks' / (service + '.lock')
        self.lock = FileLock(str(lock_path))
        Path(self.lock.lock_file).parent.mkdir(parents=True, exist_ok=True)

    def load(self):
        manifest = json.loads(self.backend.get_password(self.service, 'state') or '{}')
        if not manifest:
            return {}
        chunks = [self.backend.get_password(f"{self.service}/{manifest['generation']}/{index}", 'state')
                  for index in range(manifest['chunks'])]
        if any(chunk is None for chunk in chunks):
            raise RuntimeError('Niekompletny zapis poświadczeń Windows.')
        return json.loads(''.join(chunks))

    def save(self, state):
        # Windows limits credential blobs; tokens for multiple accounts exceed it.
        old = json.loads(self.backend.get_password(self.service, 'state') or '{}')
        payload = json.dumps(state, ensure_ascii=True)
        generation = uuid.uuid4().hex
        chunks = [payload[index:index + 900] for index in range(0, len(payload), 900)]
        for index, chunk in enumerate(chunks):
            self.backend.set_password(f'{self.service}/{generation}/{index}', 'state', chunk)
        self.backend.set_password(self.service, 'state', json.dumps({'generation': generation, 'chunks': len(chunks)}))
        for index in range(old.get('chunks', 0)):
            try:
                self.backend.delete_password(f"{self.service}/{old['generation']}/{index}", 'state')
            except Exception:
                pass  # New state is committed; old-chunk cleanup must not lose rotated tokens.
