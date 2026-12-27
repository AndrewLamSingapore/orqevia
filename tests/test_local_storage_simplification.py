"""Regression tests for the existing SQLite and atomic-publication paths."""

from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from app import atomic_json, runtime_status
from app.agent_notebooks import AgentNotebookStore
from app.job_queue import JobQueue, Provider, QueuePolicy
from app.local_knowledge import KnowledgeEngine
from app.project_workflows import ProjectWorkflowService, ProjectWorkflowStore
from app.resource_guardian import active_queue_reservations


class LocalStorageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        environment = patch.dict(
            os.environ,
            {
                "ORQEVIA_DATA_DIR": str(self.root),
                "ORQEVIA_PROJECT_WORKFLOW_DIR": str(self.root / "workflows"),
                "ORQEVIA_COMPUTE_QUEUE_DB": str(self.root / "compute-queue.db"),
            },
        )
        environment.start()
        self.addCleanup(environment.stop)

    def test_both_stores_commit_rollback_and_close(self):
        for store in (
            ProjectWorkflowStore(self.root / "workflows.db"),
            AgentNotebookStore(self.root / "notebooks.db", embedder=lambda _: [1.0, 2.0]),
        ):
            with self.subTest(store=type(store).__name__):
                transaction = store.transaction if isinstance(store, ProjectWorkflowStore) else store._transaction
                with transaction() as db:
                    db.execute("CREATE TABLE fixture_parent (id INTEGER PRIMARY KEY)")
                    db.execute("CREATE TABLE fixture_child (parent_id INTEGER REFERENCES fixture_parent(id))")
                    db.execute("INSERT INTO fixture_parent VALUES (1)")
                    self.assertTrue(db.in_transaction)
                with self.assertRaises(sqlite3.ProgrammingError):
                    db.execute("SELECT 1")
                with self.assertRaisesRegex(ValueError, "interrupted"):
                    with transaction() as db:
                        db.execute("INSERT INTO fixture_parent VALUES (2)")
                        raise ValueError("interrupted")
                with self.assertRaises(sqlite3.ProgrammingError):
                    db.execute("SELECT 1")
                with self.assertRaises(sqlite3.IntegrityError):
                    with transaction() as db:
                        db.execute("INSERT INTO fixture_parent VALUES (3)")
                        db.execute("INSERT INTO fixture_child VALUES (99)")
                with self.assertRaises(KeyboardInterrupt):
                    with transaction() as db:
                        db.execute("INSERT INTO fixture_parent VALUES (4)")
                        raise KeyboardInterrupt
                with closing(store.connect()) as db:
                    self.assertEqual([row[0] for row in db.execute("SELECT id FROM fixture_parent")], [1])
                    self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
                    self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_immediate_transaction_preserves_existing_writer_exclusion(self):
        store = ProjectWorkflowStore(self.root / "workflows.db")
        with store.transaction() as db:
            db.execute("CREATE TABLE fixture (value TEXT)")
            with closing(store.connect()) as other:
                other.execute("PRAGMA busy_timeout=0")
                with self.assertRaises(sqlite3.OperationalError):
                    other.execute("BEGIN IMMEDIATE")
        with store.transaction() as db:
            db.execute("INSERT INTO fixture VALUES ('recovered')")
        with closing(store.connect()) as db:
            self.assertEqual(db.execute("SELECT value FROM fixture").fetchone()[0], "recovered")

    def test_atomic_publication_keeps_previous_target_on_replace_failure(self):
        target = self.root / "nested" / "record.bin"
        atomic_json.atomic_write_bytes(target, b"old")
        with patch.object(atomic_json.os, "replace", side_effect=OSError("fixture failure")):
            with self.assertRaisesRegex(OSError, "fixture failure"):
                atomic_json.atomic_write_bytes(target, b"new")
        self.assertEqual(target.read_bytes(), b"old")
        self.assertEqual(list(target.parent.iterdir()), [target])
        atomic_json.atomic_write_bytes(target, b"new")
        self.assertEqual(target.read_bytes(), b"new")

    def test_atomic_publication_does_not_remove_unowned_temporary_file(self):
        target = self.root / "record.bin"
        target.write_bytes(b"old")
        temporary = self.root / ".record.bin.fixed.pending"
        temporary.write_bytes(b"unowned")
        with patch.object(atomic_json.uuid, "uuid4", return_value=SimpleNamespace(hex="fixed")):
            with self.assertRaises(FileExistsError):
                atomic_json.atomic_write_bytes(target, b"new")
        self.assertEqual(temporary.read_bytes(), b"unowned")
        self.assertEqual(target.read_bytes(), b"old")

    def test_workflow_artifact_reuse_and_failure_preserve_registered_bytes(self):
        content = "Verified evidence 中文"
        raw = content.encode("utf-8")
        stage = ProjectWorkflowService._stage_verification_artifact
        path = stage(self.root, "receipt.txt", content)
        self.assertEqual(path.parent.name, hashlib.sha256(raw).hexdigest())
        self.assertEqual(path.read_bytes(), raw)
        with patch.object(atomic_json.os, "replace", side_effect=AssertionError("must reuse exact bytes")):
            self.assertEqual(stage(self.root, "receipt.txt", content), path)
        with patch.object(atomic_json.os, "replace", side_effect=OSError("fixture failure")):
            with self.assertRaises(OSError):
                stage(self.root, "receipt.txt", "changed evidence")
        self.assertEqual(path.read_bytes(), raw)
        self.assertEqual(list(self.root.rglob("*.pending")), [])

    def test_local_upload_preserves_parser_input_before_index_publication(self):
        # The bounded upload/extraction boundary runs before any FAISS operation.
        # No model or vector engine is exercised by this particular test.
        raw = b"local fixture"
        expected = self.root / "documents" / "uploads" / (hashlib.sha256(raw).hexdigest() + ".txt")

        def reject_parser(path):
            self.assertEqual(path, expected)
            self.assertEqual(path.read_bytes(), raw)
            raise ValueError("fixture parser rejected")

        engine = KnowledgeEngine(self.root, extractor=reject_parser)
        with (
            patch.dict(sys.modules, {"faiss": SimpleNamespace()}),
            patch.object(engine, "_load", return_value=(None, [], [])),
        ):
            with self.assertRaisesRegex(ValueError, "fixture parser rejected"):
                engine.ingest("fixture.txt", raw)
            self.assertEqual(expected.read_bytes(), raw)
            self.assertFalse((engine.store / "CURRENT.json").exists())
            with patch.object(atomic_json.os, "replace", side_effect=AssertionError("must reuse exact bytes")):
                with self.assertRaisesRegex(ValueError, "fixture parser rejected"):
                    engine.ingest("fixture.txt", raw)
            expected.write_bytes(b"damaged")
            with self.assertRaisesRegex(ValueError, "Preserved upload integrity mismatch"):
                engine.ingest("fixture.txt", raw)
            self.assertEqual(expected.read_bytes(), b"damaged")

    def test_status_counts_from_one_objective_query_and_closes_connections(self):
        with closing(sqlite3.connect(self.root / "objectives.db")) as db, db:
            db.execute("CREATE TABLE objectives (id TEXT, state TEXT, steps_json TEXT)")
            db.executemany(
                "INSERT INTO objectives VALUES (?,?,?)",
                [
                    ("current", "dispatching", "[]"),
                    ("finished", "submitted", json.dumps([{"dispatch": {"state": "COMPLETED"}}])),
                    ("queued", "submitted", json.dumps([{"dispatch": {"job": {"id": "job"}}}])),
                ],
            )
        with closing(sqlite3.connect(self.root / "compute-queue.db")) as db, db:
            db.execute("CREATE TABLE compute_jobs (id TEXT, status TEXT)")
            db.execute("INSERT INTO compute_jobs VALUES ('job', 'queued')")
        calls = []
        connections = []
        connect = sqlite3.connect

        def traced_connect(*args, **kwargs):
            connection = connect(*args, **kwargs)
            connections.append(connection)
            connection.set_trace_callback(calls.append)
            return connection

        with patch.object(runtime_status.sqlite3, "connect", side_effect=traced_connect):
            observed = runtime_status.objective_count(self.root, "current")
        self.assertEqual(observed["count"], 3)
        self.assertEqual(observed["active_count"], 2)
        self.assertEqual(observed["active_count_status"], "OBSERVED")
        self.assertEqual(sum("FROM objectives" in call for call in calls), 1)
        self.assertEqual(len(connections), 2)
        for connection in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                connection.execute("SELECT 1")

    def test_status_legacy_schema_and_malformed_rows_keep_known_total(self):
        path = self.root / "objectives.db"
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE objectives (id TEXT)")
            db.execute("INSERT INTO objectives VALUES ('legacy')")
        result = runtime_status.objective_count(self.root)
        self.assertEqual((result["status"], result["count"]), ("OBSERVED", 1))
        self.assertEqual(result["active_count_status"], "UNAVAILABLE")
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("ALTER TABLE objectives ADD COLUMN state TEXT")
            db.execute("ALTER TABLE objectives ADD COLUMN steps_json TEXT")
            db.execute("UPDATE objectives SET state='submitted', steps_json='malformed'")
        result = runtime_status.objective_count(self.root)
        self.assertEqual((result["status"], result["count"]), ("OBSERVED", 1))
        self.assertEqual(result["active_count_status"], "UNAVAILABLE")


class QueueEfficiencyTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "queue.db"
        environment = patch.dict(os.environ, {"ORQEVIA_RESOURCE_GUARDIAN_PROFILE": ""})
        environment.start()
        self.addCleanup(environment.stop)
        self.provider = Provider("ollama", "local", "fast", 8192, 4096, 2)
        self.policy = QueuePolicy(global_concurrency=2, local_ram_mb=8192, local_vram_mb=4096)
        self.queue = JobQueue(self.path, self.policy)

    def test_blocked_candidates_share_only_transaction_local_occupancy(self):
        queue = self.queue
        active = queue.submit(agent="a02", prompt="active", priority="critical")
        self.assertEqual(queue.claim("worker", [self.provider])["id"], active["id"])
        blocked = [
            queue.submit(agent="a02", prompt=f"blocked {i}", priority="critical")["id"]
            for i in range(50)
        ]
        eligible = queue.submit(agent="a26", prompt="eligible", priority="normal")
        original = queue.connect
        calls = []

        @contextmanager
        def traced_connect(**kwargs):
            with original(**kwargs) as db:
                db.set_trace_callback(calls.append)
                yield db

        with patch.object(queue, "connect", side_effect=traced_connect):
            self.assertEqual(queue.claim("worker", [self.provider])["id"], eligible["id"])
        projection = "SELECT provider,agent,ram_mb,vram_mb,priority,cloud_inflight FROM compute_jobs"
        self.assertEqual(sum(projection in call for call in calls), 1)
        self.assertEqual(queue.get(active["id"])["status"], "running")
        self.assertTrue(all(queue.get(job_id)["status"] == "queued" for job_id in blocked))
        self.assertIsNone(queue.claim("worker", [self.provider]))
        queue.finish(active["id"], result="settled fixture")
        self.assertEqual(queue.claim("worker", [self.provider])["id"], blocked[0])

    def test_sparse_index_upgrade_preserves_terminal_unsettled_owners(self):
        queue = self.queue
        local = queue.submit(agent="a02", prompt="local")
        cloud = queue.submit(agent="a26", prompt="cloud")
        self.assertEqual(queue.claim("worker", [self.provider])["id"], local["id"])
        self.assertEqual(queue.claim("worker", [self.provider])["id"], cloud["id"])
        with queue.connect() as db:
            # Synthetic persisted executor ownership, not real requests.
            db.execute("UPDATE compute_jobs SET local_inflight=1 WHERE id=?", (local["id"],))
            db.execute("UPDATE compute_jobs SET cloud_inflight=1 WHERE id=?", (cloud["id"],))
            db.execute("DROP INDEX IF EXISTS idx_compute_occupancy")
        queue.cancel(local["id"])
        queue.cancel(cloud["id"])
        before = {job["id"]: queue.get(job["id"]) for job in (local, cloud)}
        queue = JobQueue(self.path, self.policy)
        with queue.connect() as db:
            indexes = {row["name"]: row["partial"] for row in db.execute("PRAGMA index_list(compute_jobs)")}
            self.assertEqual(indexes.get("idx_compute_occupancy"), 1)
            db.execute("""CREATE TABLE compute_resource_job_reservations (
                job_id TEXT, attempt INTEGER, model TEXT, provider_kind TEXT,
                memory_bytes INTEGER, profile_sha256 TEXT)""")
            reservations = active_queue_reservations(db, {})
            self.assertEqual({row["job_id"] for row in reservations}, set(before))
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual({job_id: queue.get(job_id) for job_id in before}, before)
        waiting = queue.submit(agent="a04", prompt="await capacity")
        self.assertIsNone(queue.claim("worker", [self.provider]))
        self.assertEqual(queue.recover_expired(), 0)
        self.assertEqual(queue.metrics()["actual_local_slot_owners"], 1)
        self.assertEqual(queue.metrics()["cloud_inflight"][0]["id"], cloud["id"])
        queue.settle_local(local["id"], expected_attempt=1)
        self.assertEqual(queue.claim("worker", [self.provider])["id"], waiting["id"])

    def test_guardian_decision_invalidates_occupancy_if_claim_continues(self):
        queue = JobQueue(self.path, QueuePolicy(global_concurrency=1))
        previous = queue.submit(agent="a04", prompt="previous")
        queue.claim("worker", [self.provider])
        queue.finish(previous["id"], result="fixture")
        first = queue.submit(agent="a02", prompt="first")
        second = queue.submit(agent="a26", prompt="second")
        decisions = []

        def admit(db, row, _provider):
            decisions.append(row["id"])
            # Exercise a synthetic admission extension that changes ownership
            # in the same transaction before declining the first candidate.
            db.execute("UPDATE compute_jobs SET local_inflight=1 WHERE id=?", (previous["id"],))
            return SimpleNamespace(admitted=False)

        queue.guardian = SimpleNamespace(admit=admit)
        self.assertIsNone(queue.claim("worker", [self.provider]))
        self.assertEqual(decisions, [first["id"]])
        self.assertEqual(queue.get(first["id"])["status"], "queued")
        self.assertEqual(queue.get(second["id"])["status"], "queued")


if __name__ == "__main__":
    unittest.main()
