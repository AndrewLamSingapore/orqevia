"""Offline fault/repair rehearsal using the existing pinned inventory compiler.

This is deterministic synthetic qualification, not model invocation, customer
execution authority, or an independent live-agent receipt.
"""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from django.test import SimpleTestCase, override_settings

from .lifecycle import SCAFFOLD_REVISION, scaffold_module
from .validation import validate


GOOD = 'r["quantity"] <= r["minimum"]'
FAULT = 'r["quantity"] < r["minimum"]'
SPEC = {
    "version": 1,
    "template": "inventory",
    "title": "Synthetic repair benchmark",
    "record": "Item",
    "fields": [
        {"id": "name", "type": "text", "label": "Name"},
        {"id": "quantity", "type": "integer", "label": "Quantity"},
        {"id": "minimum", "type": "integer", "label": "Minimum"},
    ],
}
EXPECTED = {"items": 3, "units_on_hand": 15, "low_stock": 2}
BOUNDARY_FAILURE = {"items": 3, "units_on_hand": 15, "low_stock": 1}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bounded_repair(source, observed, expected):
    """One fixed candidate operation, never execute a proposed patch or command."""
    if expected != EXPECTED or observed != BOUNDARY_FAILURE:
        raise ValueError("unrecognized failure")
    if source.count(FAULT) != 1 or GOOD in source:
        raise ValueError("unrecognized source state")
    return source.replace(FAULT, GOOD, 1)


@override_settings(ORQEVIA_SCAFFOLD_PREVIEW=True)
class InventoryRepairQualificationTests(SimpleTestCase):
    def test_detect_repair_and_retest_threshold_boundary(self):
        import os

        compiler = scaffold_module()
        if compiler is None:
            if os.environ.get("ORQEVIA_REQUIRE_CANONICAL_SCAFFOLD") == "1":
                self.fail("Required pinned compiler unavailable")
            self.skipTest("Pinned compiler is not packaged in this profile")
        spec = validate({"spec": SPEC, "records": []})["spec"]
        artifact = compiler.generate_inventory_project(spec)
        self.assertEqual(set(artifact.files), {"inventory.py", "config/app.json", "README.md"})
        with tempfile.TemporaryDirectory(prefix="oq-repair-ci-") as directory:
            root = Path(directory)
            for name, content in artifact.files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content.encode("utf-8"))
            source = root / "inventory.py"
            config = root / "config/app.json"
            data = root / "inventory.json"
            original_hash = digest(source)
            config_hash = digest(config)
            original = source.read_text(encoding="utf-8")

            def invoke(*args, expected_code=0):
                run = subprocess.run(
                    [sys.executable, "-I", "-B", str(source), "--data", str(data), *args],
                    cwd=root,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=10,
                )
                self.assertEqual(run.returncode, expected_code, run.stderr)
                return json.loads(run.stdout) if expected_code == 0 else None

            for name, quantity in (("Below", "4"), ("Equal", "5"), ("Above", "6")):
                invoke("add", name, quantity, "5")
            self.assertEqual(invoke("metrics"), EXPECTED)
            data_hash = digest(data)
            self.assertEqual(original.count(GOOD), 1)
            self.assertNotIn(FAULT, original)
            source.write_bytes(original.replace(GOOD, FAULT, 1).encode("utf-8"))
            broken_hash = digest(source)
            self.assertNotEqual(broken_hash, original_hash)

            # Black-box oracle detects a semantic failure even with exit code zero.
            observed = invoke("metrics")
            self.assertNotEqual(observed, EXPECTED)
            self.assertEqual(observed, BOUNDARY_FAILURE)
            source.write_bytes(bounded_repair(source.read_text(encoding="utf-8"), observed, EXPECTED).encode("utf-8"))
            repaired_hash = digest(source)

            # Re-run the unchanged oracle and verify data and config were not touched.
            self.assertEqual(invoke("metrics"), EXPECTED)
            self.assertEqual(repaired_hash, original_hash)
            self.assertEqual(digest(data), data_hash)
            self.assertEqual(digest(config), config_hash)
            invoke("add", "Invalid", "-1", "5", expected_code=2)
            self.assertEqual(digest(data), data_hash)
            self.assertEqual(invoke("metrics"), EXPECTED)

            # Recover a separately retained synthetic snapshot into a different
            # directory. Neither the delivered app nor its data needs Studio.
            backup = data.read_bytes()
            data.write_bytes(b"invalid-json")
            invoke("metrics", expected_code=2)
            self.assertEqual(data.read_bytes(), b"invalid-json")
            data.write_bytes(backup)
            self.assertEqual(digest(data), data_hash)
            self.assertEqual(invoke("metrics"), EXPECTED)
            with tempfile.TemporaryDirectory(prefix="oq-portable-recovery-") as relocated:
                isolated = Path(relocated)
                for name in artifact.files:
                    target = isolated / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes((root / name).read_bytes())
                restored = isolated / "restored.json"
                restored.write_bytes(backup)
                result = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        "-S",
                        "-B",
                        str(isolated / "inventory.py"),
                        "--data",
                        str(restored),
                        "metrics",
                    ],
                    cwd=isolated,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout), EXPECTED)
                self.assertEqual(digest(restored), data_hash)
                self.assertEqual(digest(isolated / "inventory.py"), original_hash)
                self.assertEqual(digest(isolated / "config/app.json"), config_hash)
            print(
                json.dumps(
                    {
                        "classification": "SYNTHETIC_FIXED_REPAIR_REHEARSAL",
                        "compiler_revision": SCAFFOLD_REVISION,
                        "baseline_sha256": original_hash,
                        "fault_sha256": broken_hash,
                        "repaired_sha256": repaired_hash,
                        "baseline_metrics": EXPECTED,
                        "fault_metrics": observed,
                        "retest_metrics": EXPECTED,
                        "repair_attempts": 1,
                        "live_intelligence_invoked": False,
                    },
                    sort_keys=True,
                )
            )

    def test_repair_rejects_unrecognized_or_ambiguous_failure(self):
        for source, observed in (
            (FAULT, EXPECTED),
            (FAULT + FAULT, BOUNDARY_FAILURE),
            (GOOD, BOUNDARY_FAILURE),
            (FAULT + GOOD, BOUNDARY_FAILURE),
        ):
            with self.subTest(source=source, observed=observed):
                with self.assertRaises(ValueError):
                    bounded_repair(source, observed, EXPECTED)
