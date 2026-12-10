"""Regression tests for structural validation, not domain algorithm qualification."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "algorithm_assurance.py"
SPEC = importlib.util.spec_from_file_location("algorithm_assurance", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class AssuranceTests(unittest.TestCase):
    def setUp(self):
        self.registry = MODULE.load_registry(MODULE.DEFAULT)

    def test_seed_never_authorizes(self):
        result = MODULE.assess(self.registry)
        self.assertEqual(result["repositories"], 10)
        self.assertGreaterEqual(result["registered_components"], 10)
        self.assertFalse(result["production_authorized"])
        self.assertEqual(result["qualification"], "BLOCKED")

    def test_missing_repo(self):
        self.registry["repositories"].pop()
        with self.assertRaises(ValueError):
            MODULE.assess(self.registry)

    def test_duplicate_repo(self):
        self.registry["repositories"][1] = copy.deepcopy(self.registry["repositories"][0])
        with self.assertRaises(ValueError):
            MODULE.assess(self.registry)

    def test_duplicate_algorithm(self):
        first = self.registry["repositories"][0]["algorithms"][0]
        self.registry["repositories"][1]["algorithms"][0]["id"] = first["id"]
        with self.assertRaises(ValueError):
            MODULE.assess(self.registry)

    def test_unpinned_revision(self):
        self.registry["repositories"][0]["observed_commit"] = "main"
        with self.assertRaises(ValueError):
            MODULE.assess(self.registry)

    def test_unsafe_paths(self):
        for value in ("../outside", "/etc/passwd", "app/../x", "app//x"):
            with self.subTest(value=value):
                self.registry["repositories"][0]["algorithms"][0]["path"] = value
                with self.assertRaises(ValueError):
                    MODULE.assess(self.registry)

    def test_reject_premature_qualification(self):
        self.registry["repositories"][0]["algorithms"][0]["qualification"] = "verified"
        with self.assertRaises(ValueError):
            MODULE.assess(self.registry)

    def test_reject_premature_inventory_claim(self):
        self.registry["repositories"][0]["inventory_complete"] = True
        with self.assertRaises(ValueError):
            MODULE.assess(self.registry)

    def test_reject_retired_control_plane(self):
        self.registry["control_plane"] = "JARVIS PRIME"
        with self.assertRaises(ValueError):
            MODULE.assess(self.registry)

    def test_json_rejects_duplicates_and_nonfinite(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "input.json"
            for raw in ('{"x":1,"x":2}', '{"x":NaN}'):
                path.write_text(raw, encoding="utf-8")
                with self.assertRaises(ValueError):
                    MODULE.load_registry(path)

    def test_cli_denies_qualification(self):
        run = subprocess.run([sys.executable, "-B", str(SCRIPT), "--require-qualified"],
                             capture_output=True, text=True, check=False)
        self.assertEqual(run.returncode, 1)
        self.assertFalse(json.loads(run.stdout)["production_authorized"])


if __name__ == "__main__":
    unittest.main()
