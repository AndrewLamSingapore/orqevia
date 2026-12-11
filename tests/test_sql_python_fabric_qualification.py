"""Qualification of the existing portfolio SQL/Python event boundary.

Synthetic local databases only; no transport, live data, or execution authority.
"""

import json
from contextlib import closing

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
    ("sky-tablet", "maxwell-operations-toolkit", "living-worlds", "velyqua-website", "AndrewLamSingapore",
     "lam-flask-portfolio"),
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
