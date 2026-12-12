import logging
import threading

import pytest

from app.portfolio_recovery_worker import PortfolioRecoveryWorker


class StopAfter:
    def __init__(self, cycles):
        self.cycles = cycles
        self.waits = []

    def is_set(self):
        return len(self.waits) >= self.cycles

    def wait(self, seconds):
        self.waits.append(seconds)
        return self.is_set()


class Fabric:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.calls = []

    def recover_pending(self, **kwargs):
        self.calls.append(kwargs)
        reply = next(self.replies)
        if isinstance(reply, Exception):
            raise reply
        return reply


def receipt(attempted, projected, cursor):
    return dict(attempted=attempted, projected=projected, next_after_event_id=cursor)


def test_fair_paging_persistent_failure_and_sweep_restart(caplog):
    fabric = Fabric([receipt(2, 0, "b"), receipt(1, 1, None), receipt(2, 0, "b")])
    stop = StopAfter(3)
    worker = PortfolioRecoveryWorker(fabric, interval_seconds=5, batch_size=2)
    worker.run(stop)
    assert fabric.calls == [
        dict(limit=2, after_event_id=""),
        dict(limit=2, after_event_id="b"),
        dict(limit=2, after_event_id=""),
    ]
    assert stop.waits == [5, 5, 5]
    assert "attempted=2 projected=0" in caplog.text


def test_failed_cycle_preserves_cursor_and_redacts_error(caplog):
    fabric = Fabric([
        receipt(2, 2, "b"), RuntimeError("private payload"),
        receipt(0, 0, None), receipt(0, 0, None),
    ])
    worker = PortfolioRecoveryWorker(fabric, batch_size=2)
    worker.run(StopAfter(4))
    assert [call["after_event_id"] for call in fabric.calls] == ["", "b", "b", ""]
    assert "RuntimeError" in caplog.text
    assert "private payload" not in caplog.text


@pytest.mark.parametrize("bad", [
    receipt(2, 3, "b"), receipt(True, 0, None), receipt(2, 2, None),
    receipt(1, 1, "b"), receipt(2, 2, ""), receipt(0, 0, 42),
])
def test_bad_receipt_does_not_advance(bad, caplog):
    fabric = Fabric([bad, receipt(0, 0, None)])
    PortfolioRecoveryWorker(fabric, batch_size=2).run(StopAfter(2))
    assert [call["after_event_id"] for call in fabric.calls] == ["", ""]
    assert "ValueError" in caplog.text


@pytest.mark.parametrize("kwargs", [
    {"interval_seconds": 0}, {"interval_seconds": 301},
    {"interval_seconds": True}, {"batch_size": 0},
    {"batch_size": 101}, {"batch_size": True},
])
def test_invalid_bounds(kwargs):
    with pytest.raises(ValueError):
        PortfolioRecoveryWorker(Fabric([]), **kwargs)


def test_pre_stopped_worker_does_no_work():
    stop = threading.Event()
    stop.set()
    fabric = Fabric([])
    PortfolioRecoveryWorker(fabric).run(stop)
    assert fabric.calls == []


def test_concurrent_run_rejected_and_owner_released():
    class Reentrant:
        calls = 0

        def recover_pending(self, **kwargs):
            self.calls += 1
            with pytest.raises(RuntimeError, match="already running"):
                worker.run(StopAfter(0))
            return receipt(0, 0, None)

    fabric = Reentrant()
    worker = PortfolioRecoveryWorker(fabric)
    worker.run(StopAfter(1))
    worker.run(StopAfter(1))
    assert fabric.calls == 2


def test_actual_event_fabric_recovery_without_transport(tmp_path, monkeypatch):
    from app.event_fabric import EventFabric

    path = str(tmp_path / "events.db")
    fabric = EventFabric(path)
    event = {
        "schema_version": "1.0.0", "event_id": "recovery-worker-fixture",
        "event_type": "velyqua.observation.recorded", "source": "velyqua",
        "occurred_at": "2026-12-06T00:00:00Z",
        "correlation_id": "recovery-worker-synthetic", "subject_id": None,
        "evidence_level": "E1", "provenance": ["synthetic-fixture:no-physical-observation"],
        "payload": {"synthetic": True, "observation_available": False},
    }

    def unavailable(_event):
        raise RuntimeError("simulated interruption")

    monkeypatch.setattr(fabric, "_memory", unavailable)
    assert fabric.ingest(event)["projected"] is False
    reopened = EventFabric(path)
    PortfolioRecoveryWorker(reopened, interval_seconds=5).run(StopAfter(2))
    assert reopened.recover_pending()["attempted"] == 0
    assert len(reopened.memory.recent_episodes()) == 1
