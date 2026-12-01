"""Encrypted prototype storage. Never log decrypted customer fields."""
import base64
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

FIELDS = ('consignee_name', 'consignee_phone', 'consignee_email', 'consignee_addr')


def windows_key():
    if os.name != 'nt':
        raise RuntimeError('Windows Credential Manager is required.')
    from keyring.backends.Windows import WinVaultKeyring
    vault = WinVaultKeyring()
    service, account = 'OMS-Temu-SecureStore', 'aes256gcm-master-v1'
    encoded = vault.get_password(service, account)
    if encoded is None:
        encoded = base64.b64encode(AESGCM.generate_key(bit_length=256)).decode('ascii')
        vault.set_password(service, account, encoded)
    key = base64.b64decode(encoded, validate=True)
    if len(key) != 32:
        raise RuntimeError('Invalid encryption key.')
    return key


class SecureStore:
    def __init__(self, path, key=None):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.cipher = AESGCM(windows_key() if key is None else key)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS recipients '
                       '(id TEXT PRIMARY KEY, consignee_name TEXT NOT NULL, '
                       'consignee_phone TEXT NOT NULL, consignee_email TEXT NOT NULL, '
                       'consignee_addr TEXT NOT NULL)')

    def encrypt(self, record_id, field, value):
        nonce = os.urandom(12)
        aad = ('temu-store-v1\0' + record_id + '\0' + field).encode('utf8')
        payload = self.cipher.encrypt(nonce, value.encode('utf8'), aad)
        return base64.b64encode(nonce + payload).decode('ascii')

    def decrypt(self, record_id, field, encoded):
        payload = base64.b64decode(encoded, validate=True)
        aad = ('temu-store-v1\0' + record_id + '\0' + field).encode('utf8')
        return self.cipher.decrypt(payload[:12], payload[12:], aad).decode('utf8')

    def put(self, record_id, values):
        if not isinstance(record_id, str) or not record_id or set(values) != set(FIELDS):
            raise ValueError('Record ID and exactly four recipient fields are required.')
        encrypted = [self.encrypt(record_id, f, values[f]) for f in FIELDS]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute('INSERT OR REPLACE INTO recipients VALUES (?,?,?,?,?)',
                       [record_id, *encrypted])

    def get(self, record_id):
        with closing(sqlite3.connect(self.path)) as db, db:
            row = db.execute('SELECT * FROM recipients WHERE id=?', [record_id]).fetchone()
        if row is None:
            return None
        return {field: self.decrypt(record_id, field, value)
                for field, value in zip(FIELDS, row[1:])}
