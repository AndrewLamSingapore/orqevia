"""The compressed register must preserve every original evidence byte."""
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from collections import Counter

from scripts.restore_reconciliation_register import REGISTER, SIZE, SHA256, read_register, restore_register


class ReconciliationRegisterArchiveTests(unittest.TestCase):
    def test_original_evidence_and_classifications(self):
        archive = REGISTER.with_suffix(".json.gz")
        self.assertLess(archive.stat().st_size, SIZE)
        data = read_register(archive)
        self.assertEqual(len(data), SIZE)
        self.assertEqual(hashlib.sha256(data).hexdigest(), SHA256)
        self.assertEqual(hashlib.sha1(b"blob " + str(SIZE).encode() + b"\x00" + data,
                                     usedforsecurity=False).hexdigest(),
                         "cb5bdcd059ae2171cbc670efb91b8534148b4425")
        register = json.loads(data)
        expected = {"UNVERIFIED": 9656, "RETIRE": 11, "BLOCKED": 11, "COMPLETE": 5, "SUPERSEDE": 1}
        self.assertEqual(len(register["items"]), 9684)
        self.assertEqual(len(register["sources"]), 1666)
        self.assertEqual(register["counts"], expected)
        self.assertEqual(Counter(item["classification"] for item in register["items"]), expected)
        hashes = json.loads((REGISTER.parent / "EVIDENCE-HASHES.json").read_text(encoding="utf-8"))
        entry = next(x for x in hashes if x["file"] == REGISTER.name)
        self.assertEqual(entry["published_sha256"], SHA256)
        self.assertEqual(entry["pre_normalization_sha256"], "1683c85450ae9a8b98ced6dbb0c2b67d513ae9cdc0105a631ee27b3455fbd6d4")

    def test_offline_restore_and_no_overwrite(self):
        archive = REGISTER.with_suffix(".json.gz")
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / REGISTER.name
            self.assertEqual(restore_register(archive, output), output)
            self.assertEqual(output.read_bytes(), read_register(archive))
            self.assertEqual(restore_register(archive, output), output)
            output.write_bytes(b"other")
            with self.assertRaises(ValueError):
                restore_register(archive, output)
            self.assertEqual(output.read_bytes(), b"other")
            bad = Path(directory) / "bad.gz"
            bad.write_bytes(gzip.compress(b"corrupt"))
            with self.assertRaises(ValueError):
                restore_register(bad, Path(directory) / "must-not-exist.json")


if __name__ == "__main__":
    unittest.main()
