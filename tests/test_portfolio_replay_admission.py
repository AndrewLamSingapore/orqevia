"""Real disposable SQLite replay admission, without a second lock or queue."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

from app.event_fabric import EventFabric


def event():
    return {
        "schema_version": "1.0.0",
        "event_id": "fixture-replay-admission",
        "event_type": "qualification.fixture.recorded",
        "source": "the-portal",
        "occurred_at": "2026-12-12T00:00:00Z",
        "correlation_id": "synthetic",
        "subject_id": "replay-fixture",
        "evidence_level": "E1",
        "provenance": ["synthetic:replay"],
        "payload": {"synthetic": True},
    }


def test_projected_replay_and_conflict_are_read_only_with_reserved_writer(tmp_path, monkeypatch):
    fabric = EventFabric(str(tmp_path / "events.db"))
    value = event()
    original = fabric.ingest(value)
    assert original["inserted"] and original["projected"]
    connect = fabric.connect

    def quick_connect():
        db = connect()
        db.execute("PRAGMA busy_timeout=0")
        return db

    monkeypatch.setattr(fabric, "connect", quick_connect)
    with closing(connect()) as writer:
        writer.execute("BEGIN IMMEDIATE")
        replay = fabric.ingest(value)
        assert not replay["inserted"] and replay["projected"]
        assert all(item["replayed"] for item in replay["projections"])
        assert [item["details"] for item in replay["projections"]] == [
            item["details"] for item in original["projections"]
        ]
        try:
            fabric.ingest({**value, "payload": {"synthetic": False}})
        except ValueError as exc:
            assert "different canonical event" in str(exc)
        else:
            raise AssertionError("Conflicting replay was accepted")
        writer.rollback()
    assert fabric.recover_pending()["attempted"] == 0
    assert len(fabric.graph()) == 1


def test_concurrent_conflicting_claims_preserve_winning_canonical_event(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    first = event()
    second = {**first, "payload": {"other": True}}
    start = Barrier(2)

    def ingest(value):
        start.wait(timeout=5)
        try:
            return fabric.ingest(value)
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(ingest, (first, second)))
    receipts = [item for item in outcomes if isinstance(item, dict)]
    errors = [item for item in outcomes if isinstance(item, str)]
    assert len(receipts) == 1 and receipts[0]["inserted"] and receipts[0]["projected"]
    assert len(errors) == 1 and "different canonical event" in errors[0]
    stored = fabric.recent()[0]["payload"]
    assert stored in (first["payload"], second["payload"])
    assert fabric.graph()[0]["attributes"]["payload"] == stored
    with closing(fabric.connect()) as db:
        assert db.execute("select count(*) from portfolio_events").fetchone()[0] == 1
        assert db.execute("select count(*) from portfolio_recovery_v1").fetchone()[0] == 1
        assert db.execute("select count(*) from event_projections").fetchone()[0] == 4
    with closing(fabric.memory.connect()) as db:
        assert db.execute("select count(*) from episodic_memory").fetchone()[0] == 1
        assert db.execute("select count(*) from durable_memory").fetchone()[0] == 0
