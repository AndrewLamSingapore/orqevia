"""Qualification of the existing portfolio SQL/Python event boundary.

Synthetic local databases only; no transport, live data, or execution authority.
"""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier, Event

import pytest

from app.event_fabric import EventFabric


SOURCES = ("orqevia", "the-portal", "velyqua", "game-platform", "authority-engine")
LEVELS = ("E0", "E1", "E2", "E3", "E4", "E5")


def fixture(source, level):
    return {
        "schema_version": "1.0.0",
        "event_id": f"sql-mesh-{source}-{level}",
        "event_type": "qualification.fixture.recorded",
        "source": source,
        "occurred_at": "2026-12-12T00:00:00Z",
        "correlation_id": "sql-mesh-synthetic",
        "subject_id": f"fixture:{source}:{level}",
        "evidence_level": level,
        "provenance": ["synthetic:sql-mesh-fixture"],
        "payload": {"synthetic": True, "value": int(level[1:])},
    }


def test_existing_sources_durable_replay_and_governance(tmp_path):
    path = str(tmp_path / "events.db")
    fabric = EventFabric(path)
    events = [fixture(source, level) for source in SOURCES for level in LEVELS]
    for event in events:
        receipt = fabric.ingest(event)
        assert receipt["inserted"] and receipt["projected"]
        assert len(receipt["projections"]) == 4

    reopened = EventFabric(path)
    for event in reversed(events):
        receipt = reopened.ingest(event)
        assert not receipt["inserted"]
        assert receipt["projected"]
        assert all(item["replayed"] for item in receipt["projections"])

    rows = {row["event_id"]: row for row in reopened.recent()}
    assert set(rows) == {event["event_id"] for event in events}
    for event in events:
        assert all(rows[event["event_id"]][key] == value for key, value in event.items())

    with closing(reopened.connect()) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT count(*) FROM event_projections WHERE status='projected'").fetchone()[0] == 120
        assert db.execute("SELECT count(*) FROM semantic_graph_nodes").fetchone()[0] == 30
        assert db.execute("SELECT count(*) FROM event_evaluations").fetchone()[0] == 30
        assert db.execute("SELECT count(*) FROM cognitive_review_queue WHERE status='pending'").fetchone()[0] == 20

    assert reopened.memory.consolidate()["promoted"] == 0
    with closing(reopened.memory.connect()) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT count(*) FROM durable_memory").fetchone()[0] == 0
        episodes = db.execute("SELECT content_json FROM episodic_memory").fetchall()
        assert len(episodes) == 30
        assert {json.loads(row[0])["event_id"] for row in episodes} == set(rows)


@pytest.mark.parametrize(
    "source",
    (
        "sky-tablet",
        "maxwell-operations-toolkit",
        "living-worlds",
        "velyqua-website",
        "AndrewLamSingapore",
        "lam-flask-portfolio",
    ),
)
def test_unregistered_repository_identity_is_not_silently_admitted(tmp_path, source):
    fabric = EventFabric(str(tmp_path / "events.db"))
    with pytest.raises(ValueError):
        fabric.ingest(fixture(source, "E1"))
    assert not fabric.recent()


def test_conflicting_replay_cannot_replace_evidence(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    event = fixture("velyqua", "E2")
    fabric.ingest(event)
    with pytest.raises(ValueError, match="different canonical event"):
        fabric.ingest({**event, "payload": {"synthetic": True, "value": 99}})
    assert fabric.recent()[0]["payload"] == event["payload"]


def test_failed_projector_retries_without_replaying_successful_projectors(tmp_path, monkeypatch):
    fabric = EventFabric(str(tmp_path / "events.db"))
    event = fixture("the-portal", "E2")
    original = fabric._memory

    def unavailable(_event):
        raise RuntimeError("synthetic pre-write failure")

    monkeypatch.setattr(fabric, "_memory", unavailable)
    first = fabric.ingest(event)
    assert first["inserted"] and not first["projected"]
    monkeypatch.setattr(fabric, "_memory", original)
    second = fabric.ingest(event)
    assert not second["inserted"] and second["projected"]
    with closing(fabric.memory.connect()) as db:
        assert db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] == 1


def test_memory_write_before_receipt_failure_is_replay_safe(tmp_path, monkeypatch):
    path = str(tmp_path / "events.db")
    fabric = EventFabric(path)
    event = fixture("velyqua", "E2")
    original = fabric._memory

    def interrupted(value):
        original(value)
        raise RuntimeError("synthetic interruption after committed memory write")

    monkeypatch.setattr(fabric, "_memory", interrupted)
    assert not fabric.ingest(event)["projected"]
    reopened = EventFabric(path)
    assert reopened.ingest(event)["projected"]
    with closing(reopened.memory.connect()) as db:
        assert db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] == 1


def test_concurrent_memory_projection_has_single_episode(tmp_path, monkeypatch):
    fabric = EventFabric(str(tmp_path / "events.db"))
    event = fixture("the-portal", "E2")
    barrier = Barrier(2, timeout=5)
    original = fabric._memory

    def overlapping(value):
        barrier.wait()
        return original(value)

    monkeypatch.setattr(fabric, "_memory", overlapping)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(fabric.ingest, (event, event)))
    assert all(result["projected"] for result in results)
    with closing(fabric.memory.connect()) as db:
        assert db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] == 1
    with closing(fabric.connect()) as db:
        assert db.execute("SELECT count(*) FROM event_projections").fetchone()[0] == 4


def test_memory_id_conflict_preserves_original(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    event = fixture("orqevia", "E2")
    first = fabric._memory(event)
    with pytest.raises(ValueError, match="different canonical content"):
        fabric._memory({**event, "payload": {"synthetic": True, "value": 99}})
    assert fabric._memory(event) == first


def test_late_failure_cannot_overwrite_success_receipt(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    barrier = Barrier(2, timeout=5)
    successful = Event()

    def failing():
        barrier.wait()
        assert successful.wait(timeout=5)
        raise RuntimeError("late synthetic failure")

    def succeeding():
        barrier.wait()
        return {"verified": True}

    with ThreadPoolExecutor(max_workers=2) as pool:
        late = pool.submit(fabric._once, "receipt-fixture", "fixture", failing)
        try:
            good = pool.submit(fabric._once, "receipt-fixture", "fixture", succeeding).result(timeout=10)
            assert good["status"] == "projected"
        finally:
            successful.set()
        result = late.result(timeout=10)
    assert result["status"] == "projected"
    assert result["details"] == {"verified": True}


def test_process_exit_after_memory_commit_recovers_from_durable_inbox(tmp_path):
    path = str(tmp_path / "events.db")
    event = fixture("velyqua", "E2")
    child = """
import json
import os
import sys
from app.event_fabric import EventFabric

fabric = EventFabric(sys.argv[1])
original = fabric._memory

def interrupted(value):
    original(value)
    os._exit(77)

fabric._memory = interrupted
fabric.ingest(json.loads(sys.argv[2]))
"""
    result = subprocess.run([sys.executable, "-c", child, path, json.dumps(event)], timeout=20, check=False)
    assert result.returncode == 77
    reopened = EventFabric(path)
    with closing(reopened.memory.connect()) as db:
        assert db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] == 1
    assert reopened.recover_pending()["projected"] == 1
    assert reopened.recover_pending()["attempted"] == 0
    with closing(reopened.memory.connect()) as db:
        assert db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] == 1
    with closing(reopened.connect()) as db:
        assert db.execute("SELECT count(*) FROM event_projections WHERE status='projected'").fetchone()[0] == 4


def test_recovery_is_bounded_and_excludes_unmarked_history(tmp_path, monkeypatch):
    fabric = EventFabric(str(tmp_path / "events.db"))
    events = [fixture("velyqua", level) for level in LEVELS[:3]]
    original = fabric.project

    def interrupted(_event):
        raise RuntimeError("synthetic interruption before projection")

    monkeypatch.setattr(fabric, "project", interrupted)
    for event in events:
        with pytest.raises(RuntimeError):
            fabric.ingest(event)
    with closing(fabric.connect()) as db, db:
        db.execute("DELETE FROM portfolio_recovery_v1 WHERE event_id=?", (events[0]["event_id"],))
    monkeypatch.setattr(fabric, "project", original)
    first = fabric.recover_pending(limit=1)
    assert first["attempted"] == first["projected"] == 1
    assert first["next_after_event_id"] == events[1]["event_id"]
    second = fabric.recover_pending(limit=1, after_event_id=first["next_after_event_id"])
    assert second["attempted"] == second["projected"] == 1
    assert fabric.recover_pending()["attempted"] == 0
    assert len(fabric.recent()) == 3


@pytest.mark.parametrize("limit", [0, 101, True, 1.5])
def test_recovery_rejects_unbounded_or_invalid_limits(tmp_path, limit):
    fabric = EventFabric(str(tmp_path / "events.db"))
    with pytest.raises(ValueError):
        fabric.recover_pending(limit=limit)


def test_completed_replay_does_not_acquire_inbox_write_transaction(tmp_path, monkeypatch):
    fabric = EventFabric(str(tmp_path / "events.db"))
    event = fixture("the-portal", "E2")
    first = fabric.ingest(event)
    assert first["inserted"] and first["projected"]
    statements = []
    original = fabric.connect

    def traced():
        db = original()
        db.set_trace_callback(statements.append)
        return db

    monkeypatch.setattr(fabric, "connect", traced)
    replay = fabric.ingest(event)
    assert not replay["inserted"] and replay["projected"]
    assert replay["projections"] == [{**item, "replayed": True} for item in first["projections"]]
    assert len(statements) == 2
    assert all(statement.lstrip().upper().startswith("SELECT ") for statement in statements)

    statements.clear()
    with pytest.raises(ValueError, match="different canonical event"):
        fabric.ingest({**event, "payload": {"synthetic": True, "value": 99}})
    assert statements
    assert all(statement.lstrip().upper().startswith("SELECT ") for statement in statements)
