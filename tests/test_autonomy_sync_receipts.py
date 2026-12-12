"""Shared audit receipts must survive Windows/Linux checkout without re-dating."""
import gzip
import hashlib
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parents[1]

class SyncReceiptTests(unittest.TestCase):
    def test_every_original_receipt_has_identical_bytes(self):
        folder=ROOT/'docs/evidence/autonomy-20261013'
        index=json.loads((folder/'receipt-index.json').read_text(encoding='utf-8'))
        self.assertFalse(index['original_evidence_dates_rewritten'])
        self.assertFalse(index['production_readiness_claimed'])
        self.assertEqual(len(index['receipts']),14)
        for receipt in index['receipts']:
            with self.subTest(path=receipt['path']):
                original = folder / receipt['path']
                if receipt['path'] == 'SWEEP-20261013T012324Z.json':
                    self.assertFalse(original.exists())
                    archive = original.with_suffix('.json.gz')
                    self.assertEqual(receipt['bytes'], 1671573)
                    with gzip.open(archive, 'rb') as stream:
                        content = stream.read(receipt['bytes'] + 1)
                else:
                    content = original.read_bytes()
                self.assertEqual(len(content),receipt['bytes'])
                self.assertEqual(hashlib.sha256(content).hexdigest(),receipt['sha256'])
                self.assertIn('original_file_modified_at_utc',receipt)

    def test_compressed_receipt_has_exact_custody(self):
        folder = ROOT / 'docs/evidence/autonomy-20261013'
        archive = folder / 'SWEEP-20261013T012324Z.json.gz'
        self.assertLess(archive.stat().st_size, 1671573)
        self.assertEqual(
            hashlib.sha1(
                b'blob ' + str((folder / 'receipt-index.json').stat().st_size).encode()
                + b'\x00' + (folder / 'receipt-index.json').read_bytes(),
                usedforsecurity=False,
            ).hexdigest(),
            '9c3c2176f031ad8ce480caa3aa909f30731f5037',
        )

    def test_new_evidence_directory_is_byte_preserved(self):
        self.assertIn('docs/evidence/autonomy-20261013/** -text',
                      (ROOT/'.gitattributes').read_text(encoding='utf-8'))

if __name__=='__main__':unittest.main()
