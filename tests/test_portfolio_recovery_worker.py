"""Recovery worker uses the real event store and existing idempotent projectors."""

from contextlib import closing
from threading import Event

from app.event_fabric import EventFabric
from app.portfolio_recovery_worker import RecoveryWorker


def event(identifier):
    return {
        "schema_version": "1.0.0",
        "event_id": identifier,
        "event_type": "qualification.fixture.recorded",
        "source": "the-portal",
        "occurred_at": "2026-12-12T00:00:00Z",
        "correlation_id": identifier,
        "subject_id": identifier,
        "evidence_level": "E1",
        "provenance": ["synthetic:recovery-worker"],
        "payload": {"synthetic": True},
    }


def test_recovery_pagination_and_replay(tmp_path, monkeypatch):
    path = str(tmp_path / "events.db")
    fabric = EventFabric(path)
    original = fabric._memory

    def unavailable(_event):
        raise RuntimeError("fixture")

    monkeypatch.setattr(fabric, "_memory", unavailable)
    for identifier in ("a", "b", "c"):
        assert not fabric.ingest(event(identifier))["projected"]
    # Unmarked historical events must remain untouched.
    with closing(fabric.connect()) as db, db:
        db.execute("DELETE FROM portfolio_recovery_v1 WHERE event_id='a'")
    monkeypatch.setattr(fabric, "_memory", original)
    reopened = EventFabric(path)
    worker = RecoveryWorker(lambda: reopened, limit=1)
    assert worker.once()["projected"] == 1
    assert worker.once()["projected"] == 1
    assert worker.once()["attempted"] == 0
    assert worker.once()["attempted"] == 0
    with closing(reopened.memory.connect()) as db:
        assert db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM durable_memory").fetchone()[0] == 0


def test_background_worker_retries_transient_failure_and_stops():
    recovered = Event()
    calls = []

    class Store:
        def recover_pending(self, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                raise OSError("temporary failure")
            recovered.set()
            return {"attempted": 0, "projected": 0, "next_after_event_id": None}

    worker = RecoveryWorker(Store, interval=0.01).start()
    try:
        assert recovered.wait(timeout=5)
        assert worker.start() is worker
    finally:
        worker.stop()
    assert not worker.thread.is_alive()
    assert len(calls) >= 2
