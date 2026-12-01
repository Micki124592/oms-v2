import base64
import sqlite3
import tempfile
import unittest
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from oms.integrations.temu.secure_store import SecureStore, FIELDS


class SecureStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = SecureStore(Path(self.tmp.name) / 'test.sqlite', AESGCM.generate_key(256))
        self.values = dict(zip(FIELDS, ['Synthetic Recipient', '+48000000000',
                                      'synthetic@example.invalid', 'Synthetic Address 1']))

    def test_roundtrip_and_no_plaintext_on_disk(self):
        self.store.put('synthetic-1', self.values)
        self.assertEqual(self.store.get('synthetic-1'), self.values)
        raw = self.store.path.read_bytes()
        for value in self.values.values():
            self.assertNotIn(value.encode(), raw)

    def test_random_nonce(self):
        a = self.store.encrypt('r', FIELDS[0], 'same')
        b = self.store.encrypt('r', FIELDS[0], 'same')
        self.assertNotEqual(a, b)

    def test_tampering_rejected(self):
        a = bytearray(base64.b64decode(self.store.encrypt('r', FIELDS[0], 'value')))
        a[-1] ^= 1
        with self.assertRaises(InvalidTag):
            self.store.decrypt('r', FIELDS[0], base64.b64encode(a).decode())

    def test_cross_record_or_field_substitution_rejected(self):
        a = self.store.encrypt('r', FIELDS[0], 'value')
        for record, field in [('other', FIELDS[0]), ('r', FIELDS[1])]:
            with self.assertRaises(InvalidTag):
                self.store.decrypt(record, field, a)


if __name__ == '__main__':
    unittest.main()
