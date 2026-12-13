"""Graph projection integrity on disposable SQLite data only."""

from app.event_fabric import EventFabric


def event(event_id, source="velyqua", occurred_at="2026-12-12T01:00:00Z"):
    return {
        "schema_version": "1.0.0",
        "event_id": event_id,
        "event_type": "qualification.graph.recorded",
        "source": source,
        "occurred_at": occurred_at,
        "correlation_id": "synthetic-graph",
        "subject_id": "synthetic-shared-subject",
        "evidence_level": "E1",
        "provenance": ["synthetic:graph"],
        "payload": {"synthetic": True, "label": event_id},
    }


def test_cross_source_collision_preserves_existing_subject(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    original = event("graph-original")
    assert fabric.ingest(original)["projected"]
    before = fabric.graph()
    conflict = event("graph-conflict", source="the-portal", occurred_at="2026-12-12T02:00:00Z")
    receipt = fabric.ingest(conflict)
    assert receipt["accepted"] and not receipt["projected"]
    assert fabric.graph() == before
    graph = next(p for p in receipt["projections"] if p["projector"] == "semantic_graph")
    assert graph["status"] == "failed"
    assert "ownership conflict" in graph["details"]["message"]


def test_late_arrival_and_retry_preserve_newer_graph(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    old = event("graph-old")
    new = event("graph-new", occurred_at="2026-12-12T02:00:00Z")
    assert fabric.ingest(new)["projected"]
    before = fabric.graph()
    receipt = fabric.ingest(old)
    assert receipt["projected"]
    graph = next(p for p in receipt["projections"] if p["projector"] == "semantic_graph")
    assert graph["details"]["applied"] is False
    assert fabric.graph() == before
    assert fabric.ingest(old)["projected"]
    assert fabric.graph() == before


def test_equal_instant_has_deterministic_tiebreak(tmp_path):
    first = EventFabric(str(tmp_path / "first" / "events.db"))
    second = EventFabric(str(tmp_path / "second" / "events.db"))
    a = event("graph-tie-a")
    b = event("graph-tie-b", occurred_at="2026-12-12T09:00:00+08:00")
    for fabric, sequence in ((first, (a, b)), (second, (b, a))):
        for value in sequence:
            assert fabric.ingest(value)["projected"]
        assert fabric.graph()[0]["last_event_id"] == b["event_id"]
        assert fabric.graph()[0]["node_id"] == b["subject_id"]


def test_missing_graph_provenance_fails_closed(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    assert fabric.ingest(event("graph-original"))["projected"]
    with fabric.connect() as db:
        db.execute("UPDATE semantic_graph_nodes SET attributes_json='{}'")
    before = fabric.graph()
    receipt = fabric.ingest(event("graph-new", occurred_at="2026-12-12T02:00:00Z"))
    assert not receipt["projected"]
    assert fabric.graph() == before
