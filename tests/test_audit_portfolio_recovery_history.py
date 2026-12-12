"""Synthetic historical reconciliation audit; never accesses host databases."""

import hashlib
import json
import sqlite3
from contextlib import closing

from scripts.audit_portfolio_recovery_history import audit


def test_historical_snapshot_classification_and_no_mutation(tmp_path):
    events = tmp_path / "events.db"
    memory = tmp_path / "memory.db"
    with closing(sqlite3.connect(events)) as db, db:
        db.executescript("""
            CREATE TABLE portfolio_events(
                event_id TEXT PRIMARY KEY, source TEXT, event_type TEXT,
                evidence_level TEXT, provenance_json TEXT, payload_json TEXT
            );
            CREATE TABLE event_projections(event_id TEXT, projector TEXT, status TEXT);
            CREATE TABLE portfolio_recovery_v1(event_id TEXT PRIMARY KEY);
        """)
        for event_id in ("old-missing", "old-matching", "old-conflict", "old-duplicate", "new-marked"):
            db.execute(
                "INSERT INTO portfolio_events VALUES (?,?,?,?,?,?)",
                (event_id, "velyqua", "test.event", "E1", '["fixture"]', '{"synthetic":true}'),
            )
        db.execute("INSERT INTO portfolio_recovery_v1 VALUES ('new-marked')")
    with closing(sqlite3.connect(memory)) as db, db:
        db.execute(
            "CREATE TABLE episodic_memory(episode_id TEXT PRIMARY KEY,source TEXT,event_type TEXT,content_json TEXT)"
        )
        for i, event_id in enumerate(("old-matching", "old-conflict", "old-duplicate", "old-duplicate")):
            value = {
                "event_id": event_id,
                "payload": {"synthetic": event_id != "old-conflict"},
                "provenance": ["fixture"],
                "evidence_level": "E1",
            }
            db.execute(
                "INSERT INTO episodic_memory VALUES (?,?,?,?)",
                (str(i), "portfolio:velyqua", "portfolio.test.event", json.dumps(value)),
            )
    before = [hashlib.sha256(path.read_bytes()).hexdigest() for path in (events, memory)]
    result = audit(events, memory)
    assert result["complete"]
    assert result["counts"] == {
        "historical_incomplete": 4,
        "historical_no_located_episode": 1,
        "historical_single_matching_legacy_episode": 1,
        "historical_conflicting_episode": 1,
        "historical_ambiguous_multiple_episodes": 1,
        "marked_incomplete": 1,
    }
    assert "old-matching" not in json.dumps(result)
    assert audit(events, memory, cap=1)["complete"] is False
    assert before == [hashlib.sha256(path.read_bytes()).hexdigest() for path in (events, memory)]
