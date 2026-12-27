import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from scripts.stage_public_python_package import stage


class StageTests(unittest.TestCase):
    def test_isolated_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "candidate"
            stage(dest)
            self.assertEqual(
                {str(p.relative_to(dest)).replace("\\", "/") for p in dest.rglob("*") if p.is_file()},
                {
                    "LICENSE",
                    "pyproject.toml",
                    "orqevia_execution_lab/__init__.py",
                    "orqevia_execution_lab/evidence_product.py",
                    "orqevia_execution_lab/lab.py",
                },
            )
            result = subprocess.run(
                [sys.executable, "-S", "-m", "orqevia_execution_lab.lab", "--quantity", "800", "--units", "70"],
                cwd=dest,
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            )
            data = json.loads(result.stdout)
            self.assertEqual(data["result"]["batches"], 12)
            self.assertEqual(data["receipt_check"]["verdict"], "VALID")
            self.assertEqual(data["tampered_receipt_check"]["verdict"], "INVALID")
            with self.assertRaises(FileExistsError):
                stage(dest)
