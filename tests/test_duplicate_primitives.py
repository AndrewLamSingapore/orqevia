"""Regression for shared mechanics; independent stores and evidence stay separate."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import runpy
import sqlite3
import tempfile
import unittest

from app import atomic_json, candidate_provenance, host_metrics, onnx_embedding, repository_evaluation, ssd_thermal
from app.agent_conditioning import BehaviorProfileStore
from app.agent_runtime import AgentAuthorityRuntime
from app.contribution_ledger import ContributionLedger
from app.debate import DebateStore
from app.fabric_adapters import _sha as adapter_digest
from app.failsafe import Failsafe, FailsafeError
from app.forecast_workflow import digest as forecast_digest
from app.hyper_inference.hybrid_constraints import _unique_object
from app.mel.benchmark import file_digest
from app.memory import MemoryStore
from app.offline_survival import OfflineSurvival
from app.release_gate import ReleaseGateLedger
from scripts import benchmark_atomic_calibration_v2, benchmark_tiny_calibration


class SharedMechanicsTests(unittest.TestCase):
    def test_store_paths_threading_timeout_and_rollback_remain_distinct(self):
        specs = (
            (AgentAuthorityRuntime, "db_path", "connect", 15000, True),
            (Failsafe, "db_path", "connect", 15000, True),
            (OfflineSurvival, "db_path", "connect", 15000, True),
            (ReleaseGateLedger, "db_path", "connect", 15000, True),
            (BehaviorProfileStore, "path", "connect", 15000, False),
            (DebateStore, "path", "connect", 15000, False),
            (ContributionLedger, "path", "_connect", 5000, False),
            (MemoryStore, "path", "connect", 5000, False),
        )
        with closing(sqlite3.connect(":memory:")) as baseline:
            expected_foreign_keys = baseline.execute("PRAGMA foreign_keys").fetchone()[0]
            expected_isolation = baseline.isolation_level
        with tempfile.TemporaryDirectory() as directory:
            for cls, path_attr, method, timeout, cross_thread in specs:
                with self.subTest(store=cls.__name__):
                    path = Path(directory) / f"{cls.__name__}.db"
                    store = cls.__new__(cls)
                    setattr(store, path_attr, str(path))
                    with closing(getattr(store, method)()) as db:
                        self.assertEqual(
                            Path(db.execute("PRAGMA database_list").fetchone()["file"]).resolve(), path.resolve()
                        )
                        self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], timeout)
                        self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], expected_foreign_keys)
                        self.assertEqual(db.isolation_level, expected_isolation)
                        self.assertIs(db.row_factory, sqlite3.Row)
                        db.execute("CREATE TABLE probe (value INTEGER)")
                        with self.assertRaises(RuntimeError):
                            with db:
                                db.execute("INSERT INTO probe VALUES (1)")
                                raise RuntimeError("rollback")
                        self.assertEqual(db.execute("SELECT COUNT(*) AS n FROM probe").fetchone()["n"], 0)
                        with ThreadPoolExecutor(max_workers=1) as executor:
                            result = executor.submit(lambda: db.execute("SELECT 1").fetchone()[0])
                            if cross_thread:
                                self.assertEqual(result.result(), 1)
                            else:
                                with self.assertRaises(sqlite3.ProgrammingError):
                                    result.result()
            self.assertEqual(len(list(Path(directory).glob("*.db"))), len(specs))

    def test_notebook_and_workflow_share_mechanics_not_databases(self):
        from app.agent_notebooks import AgentNotebookStore
        from app.project_workflows import ProjectWorkflowStore
        from app.sqlite_connections import immediate_transaction

        with tempfile.TemporaryDirectory() as directory:
            for cls, name, timeout in (
                (AgentNotebookStore, "_transaction", 15000),
                (ProjectWorkflowStore, "transaction", 30000),
            ):
                with self.subTest(store=cls.__name__):
                    store = cls.__new__(cls)
                    store.path = Path(directory) / f"{cls.__name__}.db"
                    transaction = getattr(store, name)
                    with transaction() as db:
                        self.assertTrue(db.in_transaction)
                        self.assertEqual(db.execute("PRAGMA busy_timeout").fetchone()[0], timeout)
                        self.assertEqual(db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
                        self.assertIs(db.row_factory, sqlite3.Row)
                        db.execute("CREATE TABLE parent (id INTEGER PRIMARY KEY)")
                        db.execute("CREATE TABLE child (id INTEGER REFERENCES parent(id))")
                        db.execute("INSERT INTO parent VALUES (1)")
                    with self.assertRaises(sqlite3.ProgrammingError):
                        db.execute("SELECT 1")
                    with self.assertRaises(sqlite3.IntegrityError):
                        with transaction() as db:
                            db.execute("INSERT INTO parent VALUES (2)")
                            db.execute("INSERT INTO child VALUES (999)")
                    with self.assertRaises(sqlite3.ProgrammingError):
                        db.execute("SELECT 1")
                    with self.assertRaises(KeyboardInterrupt):
                        with transaction() as db:
                            db.execute("INSERT INTO parent VALUES (3)")
                            raise KeyboardInterrupt()
                    with closing(store.connect()) as db:
                        self.assertEqual([row[0] for row in db.execute("SELECT id FROM parent")], [1])
                        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(len(list(Path(directory).glob("*.db"))), 2)

        with self.assertRaisesRegex(ValueError, "connect failed"):
            def fail():
                raise ValueError("connect failed")
            with immediate_transaction(fail):
                self.fail("transaction must not enter after connect fails")

    def test_memory_remains_standalone_for_revision_benchmark(self):
        source = Path(__file__).resolve().parents[1] / "app/memory.py"
        standalone_store = runpy.run_path(str(source))["MemoryStore"]
        with tempfile.TemporaryDirectory() as directory:
            path = str(Path(directory) / "memory.db")
            packaged = MemoryStore(path)
            standalone = standalone_store(path)
            self.assertEqual(standalone.search("unseen fixture"), packaged.search("unseen fixture"))

    def test_failsafe_preserves_freeze_and_owner_recovery(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "failsafe.db"
            guard = Failsafe(path)
            guard.freeze(reason="synthetic test")
            recovered = Failsafe(path)
            with self.assertRaises(PermissionError):
                recovered.assert_consequential_execution_allowed()
            recovered.request_recovery(reason="synthetic recovery", changed_by="fixture")
            recovered.begin_validation(reason="validate", changed_by="fixture")
            with self.assertRaises(FailsafeError):
                recovered.validate_recovery(checks_passed=True, reason="validate", changed_by="fixture")
            with self.assertRaises(PermissionError):
                recovered.assert_consequential_execution_allowed()
            recovered.validate_recovery(
                checks_passed=True, reason="validated", changed_by="fixture", owner_approval_id="synthetic-test-only"
            )
            recovered.assert_consequential_execution_allowed()

    def test_file_digest_is_identical_for_empty_binary_and_multichunk_files(self):
        functions = (candidate_provenance._sha256, onnx_embedding.file_sha256,
                     repository_evaluation.digest, file_digest)
        for function in functions:
            self.assertIs(function, atomic_json.file_sha256)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.bin"
            for raw in (b"", b"\x00\xff", bytes(range(256)) * 8193):
                path.write_bytes(raw)
                expected = hashlib.sha256(raw).hexdigest()
                for function in functions:
                    self.assertEqual(function(path), expected)
            path.unlink()
            for function in functions:
                with self.assertRaises(FileNotFoundError):
                    function(path)

    def test_ascii_digests_preserve_non_ascii_wire_bytes_and_reject_nonfinite(self):
        from app import fabric_foundations, fabric_runtime, mlp_fabric

        self.assertIs(adapter_digest, forecast_digest)
        self.assertIs(fabric_runtime._hash, adapter_digest)
        self.assertIs(mlp_fabric._digest, adapter_digest)
        self.assertIs(fabric_runtime._json, atomic_json.ascii_canonical_json)
        self.assertIs(adapter_digest, atomic_json.ascii_json_digest)
        for value in ({}, {"中文": "Ω", "number": -0.0}, [1, True, None, {"b": 2, "a": 1}]):
            old_bytes = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
            self.assertEqual(adapter_digest(value), hashlib.sha256(old_bytes).hexdigest())
            self.assertEqual(mlp_fabric._canonical(value), old_bytes)
            self.assertEqual(fabric_runtime._json(value).encode(), old_bytes)
            self.assertEqual(fabric_foundations._canonical(value), atomic_json.canonical_json(value))
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ValueError):
                adapter_digest({"bad": value})
        self.assertEqual(atomic_json.canonical_json({"中文": "Ω"}), '{"中文":"Ω"}')

    def test_json_hook_shares_syntax_not_domain_checks(self):
        self.assertIs(_unique_object, atomic_json.reject_duplicate_keys)
        self.assertIs(ssd_thermal._unique_json, host_metrics._unique_json)
        for raw in (b'{"k":1,"k":2}', b'{"nested":{"k":1,"k":2}}'):
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                json.loads(raw, object_pairs_hook=_unique_object)
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                host_metrics._unique_json(raw)
        self.assertEqual(host_metrics._unique_json(b'{"k":{"value":2}}'), {"k": {"value": 2}})
        with self.assertRaisesRegex(ValueError, "JSON object required"):
            host_metrics._unique_json(b"[]")

    def test_calibration_v2_reuses_fixture_combiner_without_changing_v1(self):
        self.assertIs(benchmark_atomic_calibration_v2.combine, benchmark_tiny_calibration.combine)
        rows, labels = benchmark_atomic_calibration_v2.combine((103, 107))
        self.assertEqual(len(rows), 96)
        self.assertEqual(len(labels), 96)
        self.assertEqual((rows[:48], labels[:48]), benchmark_tiny_calibration.group(103))
        self.assertEqual((rows[48:], labels[48:]), benchmark_tiny_calibration.group(107))


if __name__ == "__main__":
    unittest.main()
