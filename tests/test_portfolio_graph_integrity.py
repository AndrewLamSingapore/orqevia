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


def test_explicit_subject_cannot_replace_generated_event_node(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    original = event("implicit-node")
    original.pop("subject_id")
    assert fabric.ingest(original)["projected"]
    before = fabric.graph()
    collision = event("explicit-node", occurred_at="2026-12-12T02:00:00Z")
    collision["subject_id"] = "event:implicit-node"
    result = fabric.ingest(collision)
    assert result["accepted"] and not result["projected"]
    assert fabric.graph() == before
    assert not fabric.ingest(collision)["projected"]
    assert fabric.graph() == before


def test_generated_event_node_cannot_replace_explicit_subject(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    original = event("explicit-node")
    original["subject_id"] = "event:implicit-node"
    assert fabric.ingest(original)["projected"]
    before = fabric.graph()
    collision = event("implicit-node", occurred_at="2026-12-12T02:00:00Z")
    collision.pop("subject_id")
    assert not fabric.ingest(collision)["projected"]
    assert fabric.graph() == before


def test_malformed_payload_identity_cannot_create_graph_nodes(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    for i, value in enumerate((True, False, 1, 0, {}, [], ["id"], "", "   ")):
        invalid = event(f"invalid-identity-{i}")
        invalid.pop("subject_id")
        invalid["payload"]["entity_id"] = value
        receipt = fabric.ingest(invalid)
        assert receipt["accepted"] and not receipt["projected"]
        assert fabric.graph() == []


def test_valid_legacy_subject_and_payload_id_preserve_same_reference(tmp_path):
    fabric = EventFabric(str(tmp_path / "events.db"))
    first = event("first-identity")
    first["subject_id"] = "existing-id"
    assert fabric.ingest(first)["projected"]
    later = event("later-identity", occurred_at="2026-12-12T03:00:00Z")
    later.pop("subject_id")
    later["payload"]["entity_id"] = "existing-id"
    assert fabric.ingest(later)["projected"]
    assert len(fabric.graph()) == 1
    assert fabric.graph()[0]["node_id"] == "existing-id"
    assert fabric.graph()[0]["last_event_id"] == "later-identity"


def test_identity_conflict_recovery_only_retries_failed_graph_projection(tmp_path, monkeypatch):
    """Combined identity and replay semantics must preserve accepted receipts."""
    from contextlib import closing

    fabric = EventFabric(str(tmp_path / "events.db"))
    original = event("combined-generated-node")
    original.pop("subject_id")
    assert fabric.ingest(original)["projected"]
    before = fabric.graph()
    collision = event("combined-explicit-node", occurred_at="2026-12-12T02:00:00Z")
    collision["subject_id"] = "event:combined-generated-node"
    initial = fabric.ingest(collision)
    assert initial["accepted"] and initial["inserted"] and not initial["projected"]
    successful = {
        item["projector"]: item["details"]
        for item in initial["projections"]
        if item["status"] == "projected"
    }
    assert set(successful) == {
        "governed_memory_candidate", "bounded_cognitive_review", "evaluation_record"
    }

    attempts = []
    once = fabric._once

    def tracked_once(event_id, projector, action):
        attempts.append((event_id, projector))
        return once(event_id, projector, action)

    monkeypatch.setattr(fabric, "_once", tracked_once)
    retry = fabric.ingest(collision)
    assert not retry["inserted"] and not retry["projected"]
    assert {p["projector"]: p["details"] for p in retry["projections"]
            if p["status"] == "projected" and p["replayed"]} == successful
    failed = next(p for p in retry["projections"] if p["projector"] == "semantic_graph")
    assert failed["status"] == "failed"
    assert "identity conflict" in failed["details"]["message"]
    assert attempts == [(collision["event_id"], "semantic_graph")]
    attempts.clear()
    recovery = fabric.recover_pending()
    assert recovery["attempted"] == 1 and recovery["projected"] == 0
    assert attempts == [(collision["event_id"], "semantic_graph")]
    assert fabric.graph() == before
    with closing(fabric.memory.connect()) as db:
        assert db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM durable_memory").fetchone()[0] == 0
