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
