"""Internal SQLite ownership must close handles after commit or rollback."""

import sqlite3
from contextlib import closing

import pytest

from app.event_fabric import EventFabric
from tests.test_sql_python_fabric_qualification import fixture


def test_internal_fabric_and_memory_connections_close(tmp_path, monkeypatch):
    opened = []

    def tracked(store):
        def connect():
            db = sqlite3.connect(store.path)
            db.row_factory = sqlite3.Row
            opened.append(db)
            return db

        monkeypatch.setattr(store, "connect", connect)

    fabric = EventFabric(str(tmp_path / "events.db"))
    tracked(fabric)
    tracked(fabric.memory)
    event = fixture("the-portal", "E2")

    assert fabric.ingest(event)["projected"] is True
    assert fabric.ingest(event)["inserted"] is False
    with pytest.raises(ValueError, match="different canonical event"):
        fabric.ingest({**event, "payload": {"synthetic": True, "value": 99}})

    with pytest.raises(ValueError, match="different canonical content"):
        fabric._memory({**event, "payload": {"synthetic": True, "value": 99}})

    assert len(fabric.recent()) == len(fabric.graph()) == len(fabric.reviews()) == 1
    assert fabric.recover_pending()["attempted"] == 0
    assert len(fabric.memory.recent_episodes()) == 1
    assert fabric.memory.consolidate()["promoted"] == 0
    assert opened
    for db in opened:
        with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
            db.execute("SELECT 1")

    # Callers still own connections returned by the public connect method.
    with closing(fabric.connect()) as db:
        with db:
            assert db.execute("SELECT count(*) FROM portfolio_events").fetchone()[0] == 1
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_completed_replay_uses_one_owned_connection(tmp_path, monkeypatch):
    fabric = EventFabric(str(tmp_path / "events.db"))
    event = fixture("the-portal", "E2")
    original = fabric.ingest(event)
    opened = []
    statements = []
    connect = fabric.connect

    def tracked():
        db = connect()
        opened.append(db)
        db.set_trace_callback(statements.append)
        return db

    def unexpected(_event):
        pytest.fail("completed replay must not execute projectors")

    monkeypatch.setattr(fabric, "connect", tracked)
    monkeypatch.setattr(fabric, "project", unexpected)
    replay = fabric.ingest(event)
    assert replay == {
        **original,
        "inserted": False,
        "projections": [{**item, "replayed": True} for item in original["projections"]],
    }
    assert len(opened) == 1
    reads = [sql for sql in statements if sql.lower().startswith("select") and "event_projections" in sql.lower()]
    assert len(reads) == 1
    # A completed replay now compares the immutable inbox row before reading
    # the receipts. It must neither request a writer nor open a transaction.
    assert len(statements) == 2
    assert statements[0].lower().startswith("select") and "portfolio_events" in statements[0].lower()
    assert statements[1] == reads[0]
    with pytest.raises(sqlite3.ProgrammingError, match="closed database"):
        opened[0].execute("SELECT 1")
    with pytest.raises(ValueError, match="different canonical event"):
        fabric.ingest({**event, "payload": {"synthetic": True, "value": 99}})


def test_unknown_projection_cannot_substitute_for_missing_receipt(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    event = fixture("velyqua", "E2")
    first = fabric.ingest(event)
    assert first["projected"]
    with closing(fabric.connect()) as db, db:
        db.execute(
            "UPDATE event_projections SET projector=? WHERE event_id=? AND projector=?",
            ("unregistered_fixture", event["event_id"], "evaluation_record"),
        )
    replay = fabric.ingest(event)
    assert replay["projected"]
    assert [item["projector"] for item in replay["projections"]] == [
        item["projector"] for item in first["projections"]
    ]
    assert replay["projections"][-1]["replayed"] is False
    assert all(item["replayed"] for item in replay["projections"][:-1])


def test_partial_replay_retries_only_unfinished_projection(tmp_path, monkeypatch):
    fabric = EventFabric(str(tmp_path / "events.db"))
    event = fixture("the-portal", "E2")
    memory = fabric._memory

    def fail(_event):
        raise RuntimeError("synthetic failure")

    monkeypatch.setattr(fabric, "_memory", fail)
    first = fabric.ingest(event)
    assert not first["projected"]
    assert first["projections"][0]["status"] == "failed"
    assert all(item["status"] == "projected" for item in first["projections"][1:])
    monkeypatch.setattr(fabric, "_memory", memory)
    calls = []
    once = fabric._once

    def tracked(event_id, projector, action):
        calls.append(projector)
        return once(event_id, projector, action)

    monkeypatch.setattr(fabric, "_once", tracked)
    assert fabric.recover_pending()["projected"] == 1
    assert calls == ["governed_memory_candidate"]
    assert fabric.recover_pending()["attempted"] == 0
    replay = fabric.ingest(event)
    assert replay["projected"] and not replay["inserted"]
    assert replay["projections"][1:] == [
        {**item, "replayed": True} for item in first["projections"][1:]
    ]
    assert calls == ["governed_memory_candidate"]
    with closing(fabric.memory.connect()) as db:
        assert db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] == 1
