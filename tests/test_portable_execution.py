import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

from app.evidence_product import validate_receipt
from scripts.build_portable_execution import FILES, ROOT, build
from scripts.public_execution_lab import execute


class PortableExecutionTests(unittest.TestCase):
    def test_reproducible_package_and_independent_sdk_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            archive = folder / "execution.pyz"
            receipt = build(archive)
            other = folder / "repeat.pyz"
            build(other)
            self.assertEqual(archive.read_bytes(), other.read_bytes())
            self.assertEqual(receipt["sha256"], hashlib.sha256(archive.read_bytes()).hexdigest())
            with zipfile.ZipFile(archive) as z:
                self.assertEqual(set(z.namelist()), set(FILES) | {"__main__.py"})
                self.assertIsNone(z.testzip())
                for name in FILES:
                    self.assertEqual(z.read(name), (ROOT / name).read_bytes())
            # Test the delivered archive, not imports from the source checkout.
            delivered = folder / "portable launch Ω"
            delivered.mkdir()
            copied_archive = delivered / "ORQEVIA lab.pyz"
            shutil.copyfile(archive, copied_archive)
            self.assertEqual(archive.read_bytes(), copied_archive.read_bytes())
            working = folder / "clean working directory"
            working.mkdir()
            untrusted = folder / "untrusted imports"
            (untrusted / "app").mkdir(parents=True)
            (untrusted / "app" / "__init__.py").write_text(
                "raise RuntimeError('unexpected external import')\n", encoding="utf-8"
            )
            env = {**os.environ, "PYTHONPATH": str(untrusted)}
            for quantity, units in (("800", "70"), ("1", "100000"), ("100000", "1")):
                completed = subprocess.run(
                    [sys.executable, "-I", "-S", str(copied_archive), "--quantity", quantity, "--units", units],
                    cwd=working,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=30,
                )
                actual = json.loads(completed.stdout)
                self.assertEqual(actual["result"], execute(quantity, units)["result"])
                self.assertEqual(actual["receipt_check"]["verdict"], "VALID")
                self.assertEqual(validate_receipt(actual["receipt"])["verdict"], "VALID")
                self.assertEqual(actual["ledger_check"]["verdict"], "VALID")
                self.assertEqual(actual["ledger_check"]["events"], 5)
                self.assertEqual(actual["tampered_receipt_check"]["verdict"], "INVALID")
                self.assertEqual(actual["receipt"]["envelope"]["verification"]["state"], "PARTIAL")
                self.assertIsNone(actual["receipt"]["signature"])
            invalid = subprocess.run(
                [sys.executable, "-I", "-S", str(copied_archive), "--quantity", "100001"],
                cwd=working,
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertNotEqual(invalid.returncode, 0)
            self.assertEqual(invalid.stdout, "")
            self.assertEqual(list(working.iterdir()), [])
            self.assertEqual(list(delivered.iterdir()), [copied_archive])
            self.assertEqual(copied_archive.read_bytes(), archive.read_bytes())
            with self.assertRaises(FileExistsError):
                build(archive)


if __name__ == "__main__":
    unittest.main()
