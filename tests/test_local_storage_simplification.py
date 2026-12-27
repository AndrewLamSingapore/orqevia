"""Regression tests for the existing SQLite and atomic-publication paths."""

from contextlib import closing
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
from app.local_knowledge import KnowledgeEngine
from app.project_workflows import ProjectWorkflowService, ProjectWorkflowStore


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


if __name__ == "__main__":
    unittest.main()
