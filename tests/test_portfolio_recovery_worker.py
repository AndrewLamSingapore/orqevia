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
    assert "attempted=2 projected=0 failed_in_page=2 page_saturated=True cycle_ms=" in caplog.text


def test_failed_cycle_preserves_cursor_and_redacts_error(caplog):
    fabric = Fabric(
        [
            receipt(2, 2, "b"),
            RuntimeError("private payload"),
            receipt(0, 0, None),
            receipt(0, 0, None),
        ]
    )
    worker = PortfolioRecoveryWorker(fabric, batch_size=2)
    worker.run(StopAfter(4))
    assert [call["after_event_id"] for call in fabric.calls] == ["", "b", "b", ""]
    assert "portfolio_recovery_cycle_failed error=RuntimeError cycle_ms=" in caplog.text
    assert "private payload" not in caplog.text


@pytest.mark.parametrize(
    "bad",
    [
        receipt(2, 3, "b"),
        receipt(True, 0, None),
        receipt(2, 2, None),
        receipt(1, 1, "b"),
        receipt(2, 2, ""),
        receipt(0, 0, 42),
    ],
)
def test_bad_receipt_does_not_advance(bad, caplog):
    fabric = Fabric([bad, receipt(0, 0, None)])
    PortfolioRecoveryWorker(fabric, batch_size=2).run(StopAfter(2))
    assert [call["after_event_id"] for call in fabric.calls] == ["", ""]
    assert "ValueError" in caplog.text


@pytest.mark.parametrize(
    "kwargs",
    [
        {"interval_seconds": 0},
        {"interval_seconds": 301},
        {"interval_seconds": True},
        {"batch_size": 0},
        {"batch_size": 101},
        {"batch_size": True},
    ],
)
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
        "schema_version": "1.0.0",
        "event_id": "recovery-worker-fixture",
        "event_type": "velyqua.observation.recorded",
        "source": "velyqua",
        "occurred_at": "2026-12-06T00:00:00Z",
        "correlation_id": "recovery-worker-synthetic",
        "subject_id": None,
        "evidence_level": "E1",
        "provenance": ["synthetic-fixture:no-physical-observation"],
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


def test_service_is_disabled_without_explicit_configuration(tmp_path, monkeypatch):
    from app.portfolio_recovery_service import start_configured_recovery

    root = tmp_path / "unused"
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(root))
    monkeypatch.delenv("ORQEVIA_PORTFOLIO_RECOVERY_ENABLED", raising=False)
    assert start_configured_recovery() is None
    monkeypatch.setenv("ORQEVIA_PORTFOLIO_RECOVERY_ENABLED", "invalid")
    assert start_configured_recovery() is None
    assert not root.exists()


def test_local_volume_ownership_and_takeover(tmp_path):
    from app.portfolio_recovery_service import RecoveryService

    first_ready = threading.Event()
    second_ready = threading.Event()

    class ReadyFabric:
        def __init__(self, ready):
            self.ready = ready

        def recover_pending(self, **kwargs):
            self.ready.set()
            return receipt(0, 0, None)

    first = RecoveryService(tmp_path, lambda: ReadyFabric(first_ready), retry_seconds=1)
    second = RecoveryService(tmp_path, lambda: ReadyFabric(second_ready), retry_seconds=1)
    first.start()
    try:
        assert first_ready.wait(5)
        second.start()
        try:
            assert not second_ready.wait(0.2)
            assert first.stop()
            assert second_ready.wait(5)
        finally:
            assert second.stop()
    finally:
        assert first.stop()


@pytest.mark.parametrize("memory_name", ["orqevia-memory.db", "custom-recovery-memory.db"])
def test_configured_service_runs_actual_local_recovery(tmp_path, monkeypatch, memory_name):
    import time

    from app.event_fabric import EventFabric
    from app.portfolio_recovery_service import start_configured_recovery

    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_MEMORY_DB", str(tmp_path / memory_name))
    monkeypatch.setenv("ORQEVIA_PORTFOLIO_RECOVERY_ENABLED", "1")
    from app.memory import MemoryStore

    fabric = EventFabric(str(tmp_path / "portfolio-events.db"), memory=MemoryStore())
    event = {
        "schema_version": "1.0.0",
        "event_id": "configured-recovery-fixture",
        "event_type": "velyqua.observation.recorded",
        "source": "velyqua",
        "occurred_at": "2026-12-06T00:00:00Z",
        "correlation_id": "configured-recovery-synthetic",
        "subject_id": None,
        "evidence_level": "E1",
        "provenance": ["synthetic-fixture:no-physical-observation"],
        "payload": {"synthetic": True, "observation_available": False},
    }

    def unavailable(_event):
        raise RuntimeError("simulated interruption")

    monkeypatch.setattr(fabric, "_memory", unavailable)
    assert fabric.ingest(event)["projected"] is False
    service = start_configured_recovery()
    assert service is not None
    try:
        # Observe the durable receipt without manually invoking recovery.
        from contextlib import closing

        deadline = time.monotonic() + 5
        while True:
            with closing(fabric.connect()) as db:
                completed = db.execute("select count(*) from event_projections where status='projected'").fetchone()[0]
            if completed == 4 or time.monotonic() >= deadline:
                break
            time.sleep(0.02)
        assert completed == 4
        assert len(fabric.memory.recent_episodes()) == 1
    finally:
        assert service.stop()


def test_process_death_releases_local_volume_ownership(tmp_path):
    import subprocess
    import sys
    import time
    from pathlib import Path

    from app.portfolio_recovery_service import RecoveryService

    # Independent interpreter owns the actual service lock, not a mock lock.
    child_code = """
import sys
import threading
from pathlib import Path
from app.portfolio_recovery_service import RecoveryService

root = Path(sys.argv[1])

class Fabric:
    def recover_pending(self, **kwargs):
        (root / "child-ready").touch()
        return dict(attempted=0, projected=0, next_after_event_id=None)

service = RecoveryService(root, Fabric, retry_seconds=1)
service.start()
threading.Event().wait()
"""
    child = subprocess.Popen(
        [sys.executable, "-B", "-c", child_code, str(tmp_path)],
        cwd=Path(__file__).resolve().parents[1],
    )
    contender_ready = threading.Event()

    class Contender:
        def recover_pending(self, **kwargs):
            contender_ready.set()
            return receipt(0, 0, None)

    contender = RecoveryService(tmp_path, Contender, retry_seconds=1)
    started = False
    try:
        deadline = time.monotonic() + 10
        while not (tmp_path / "child-ready").exists() and time.monotonic() < deadline:
            assert child.poll() is None
            time.sleep(0.02)
        assert (tmp_path / "child-ready").exists()
        contender.start()
        started = True
        assert not contender_ready.wait(1.2)
        assert child.poll() is None
        child.kill()
        child.wait(timeout=10)
        assert contender_ready.wait(10)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait(timeout=10)
        if started:
            assert contender.stop()


def test_shutdown_timeout_retains_fence_until_worker_exits(tmp_path, caplog):
    from app.portfolio_recovery_service import RecoveryService

    entered = threading.Event()
    release = threading.Event()
    contender_ready = threading.Event()

    class Blocked:
        def recover_pending(self, **kwargs):
            entered.set()
            assert release.wait(10)
            return receipt(0, 0, None)

    class Contender:
        def recover_pending(self, **kwargs):
            contender_ready.set()
            return receipt(0, 0, None)

    owner = RecoveryService(tmp_path, Blocked, retry_seconds=1)
    contender = RecoveryService(tmp_path, Contender, retry_seconds=1)
    started = False
    owner.start()
    try:
        assert entered.wait(5)
        assert owner.stop(timeout=0.01) is False
        assert "portfolio_recovery_shutdown_timeout" in caplog.text
        contender.start()
        started = True
        assert not contender_ready.wait(1.2)
        release.set()
        assert owner.stop()
        assert contender_ready.wait(5)
    finally:
        release.set()
        assert owner.stop()
        if started:
            assert contender.stop()


@pytest.mark.parametrize("projector", ["memory", "graph", "review", "evaluation"])
def test_process_crash_after_projector_commit_before_receipt(tmp_path, projector, monkeypatch):
    import subprocess
    import sys
    from contextlib import closing
    from pathlib import Path

    from app.event_fabric import EventFabric

    # Real SQLite side effect commits, then the separate interpreter dies
    # before EventFabric can record the projection receipt.
    child_code = """
import os
import sys
from app.event_fabric import EventFabric

fabric = EventFabric(sys.argv[1])
name = "_" + sys.argv[2]
original = getattr(fabric, name)

def crash_after_effect(event):
    original(event)
    os._exit(73)

setattr(fabric, name, crash_after_effect)
fabric.ingest({
    "schema_version": "1.0.0",
    "event_id": "recovery-crash-fixture",
    "event_type": "velyqua.observation.recorded",
    "source": "velyqua",
    "occurred_at": "2026-12-06T00:00:00Z",
    "correlation_id": "recovery-crash-synthetic",
    "subject_id": None,
    "evidence_level": "E2",
    "provenance": ["synthetic-fixture:no-physical-observation"],
    "payload": {"synthetic": True, "observation_available": False},
})
"""
    path = str(tmp_path / "events.db")
    child = subprocess.run(
        [sys.executable, "-B", "-c", child_code, path, projector],
        cwd=Path(__file__).resolve().parents[1],
        timeout=30,
        check=False,
    )
    assert child.returncode == 73
    fabric = EventFabric(path)
    projectors = ("memory", "graph", "review", "evaluation")
    receipt_count = projectors.index(projector)
    with closing(fabric.connect()) as db:
        assert db.execute("select count(*) from portfolio_events").fetchone()[0] == 1
        assert db.execute("select count(*) from portfolio_recovery_v1").fetchone()[0] == 1
        assert db.execute("select count(*) from event_projections").fetchone()[0] == receipt_count
        graph_before = [dict(row) for row in db.execute("select * from semantic_graph_nodes")]

    # A different clock makes a redundant graph update observable deterministically.
    monkeypatch.setattr("app.event_fabric.now", lambda: "2030-01-01T00:00:00+00:00")

    # Capture the already committed memory identity and timestamp to ensure
    # recovery does not overwrite or duplicate that effect.
    episodes = fabric.memory.recent_episodes()
    assert len(episodes) == 1
    PortfolioRecoveryWorker(fabric, interval_seconds=5).run(StopAfter(2))
    assert fabric.recover_pending()["attempted"] == 0
    assert fabric.memory.recent_episodes() == episodes
    with closing(fabric.connect()) as db:
        assert db.execute("select count(*) from event_projections where status='projected'").fetchone()[0] == 4
        graph_after = [dict(row) for row in db.execute("select * from semantic_graph_nodes")]
        assert len(graph_after) == 1
        if graph_before:
            assert graph_after == graph_before
        assert db.execute("select count(*) from cognitive_review_queue").fetchone()[0] == 1
        assert db.execute("select count(*) from event_evaluations").fetchone()[0] == 1


def test_concurrent_ingress_and_recovery_preserve_one_effect_per_event(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing

    from app.event_fabric import EventFabric

    path = str(tmp_path / "events.db")
    fabric = EventFabric(path)
    event = {
        "schema_version": "1.0.0",
        "event_id": "recovery-concurrent-fixture",
        "event_type": "velyqua.observation.recorded",
        "source": "velyqua",
        "occurred_at": "2026-12-06T00:00:00Z",
        "correlation_id": "recovery-concurrent-synthetic",
        "subject_id": None,
        "evidence_level": "E2",
        "provenance": ["synthetic-fixture:no-physical-observation"],
        "payload": {"synthetic": True, "observation_available": False},
    }

    def unavailable(_event):
        raise RuntimeError("synthetic interruption")

    with monkeypatch.context() as failure:
        failure.setattr(fabric, "_memory", unavailable)
        assert fabric.ingest(event)["projected"] is False

    ingress = EventFabric(path)
    recovery = EventFabric(path)
    barrier = threading.Barrier(2, timeout=10)
    for instance in (ingress, recovery):
        original = instance._memory

        def overlap(value, action=original):
            barrier.wait()
            return action(value)

        monkeypatch.setattr(instance, "_memory", overlap)

    with ThreadPoolExecutor(max_workers=2) as pool:
        replay = pool.submit(ingress.ingest, event)
        recover = pool.submit(recovery.recover_pending)
        assert replay.result(timeout=20)["projected"] is True
        result = recover.result(timeout=20)
        assert result["attempted"] == result["projected"] == 1
    assert recovery.recover_pending()["attempted"] == 0
    assert len(recovery.memory.recent_episodes()) == 1
    with closing(recovery.connect()) as db:
        assert db.execute("select count(*) from portfolio_events").fetchone()[0] == 1
        assert db.execute("select count(*) from event_projections where status='projected'").fetchone()[0] == 4
        assert db.execute("select count(*) from semantic_graph_nodes").fetchone()[0] == 1
        assert db.execute("select count(*) from cognitive_review_queue").fetchone()[0] == 1
        assert db.execute("select count(*) from event_evaluations").fetchone()[0] == 1


def test_real_failed_event_does_not_starve_later_eligible_event(tmp_path, monkeypatch):
    from contextlib import closing

    from app.event_fabric import EventFabric

    fabric = EventFabric(str(tmp_path / "events.db"))
    base = {
        "schema_version": "1.0.0",
        "event_type": "velyqua.observation.recorded",
        "source": "velyqua",
        "occurred_at": "2026-12-06T00:00:00Z",
        "correlation_id": "recovery-fairness-synthetic",
        "subject_id": None,
        "evidence_level": "E1",
        "provenance": ["synthetic-fixture:no-physical-observation"],
        "payload": {"synthetic": True, "observation_available": False},
    }
    original = fabric._memory

    def unavailable(_event):
        raise RuntimeError("synthetic interruption")

    with monkeypatch.context() as failure:
        failure.setattr(fabric, "_memory", unavailable)
        for event_id in ("a-failed-fixture", "z-healthy-fixture"):
            assert fabric.ingest(dict(base, event_id=event_id))["projected"] is False

    def selective_failure(event):
        if event["event_id"] == "a-failed-fixture":
            raise RuntimeError("persistent synthetic failure")
        return original(event)

    monkeypatch.setattr(fabric, "_memory", selective_failure)
    PortfolioRecoveryWorker(fabric, batch_size=1, interval_seconds=5).run(StopAfter(4))
    with closing(fabric.connect()) as db:
        assert (
            db.execute(
                "select count(*) from event_projections where event_id=? and status='projected'",
                ("z-healthy-fixture",),
            ).fetchone()[0]
            == 4
        )
        assert (
            db.execute(
                "select count(*) from event_projections where event_id=? and status='failed'",
                ("a-failed-fixture",),
            ).fetchone()[0]
            == 1
        )
    assert len(fabric.memory.recent_episodes()) == 1
    monkeypatch.setattr(fabric, "_memory", original)
    PortfolioRecoveryWorker(fabric, batch_size=1, interval_seconds=5).run(StopAfter(2))
    assert fabric.recover_pending()["attempted"] == 0
    assert len(fabric.memory.recent_episodes()) == 2


def test_projector_failure_receipt_does_not_persist_exception_text(tmp_path):
    from contextlib import closing

    from app.event_fabric import EventFabric

    fabric = EventFabric(str(tmp_path / "events.db"))
    private_marker = "synthetic-sensitive-exception-content"

    def fail():
        raise RuntimeError(private_marker)

    receipt = fabric._once("synthetic-event", "governed_memory_candidate", fail)
    assert receipt["status"] == "failed"
    assert receipt["details"] == {"error": "RuntimeError"}
    with closing(fabric.connect()) as db:
        stored = db.execute("select details_json from event_projections").fetchone()[0]
    assert private_marker not in stored
    assert fabric._once("synthetic-event", "governed_memory_candidate", lambda: {"ok": True})["status"] == "projected"


def test_transport_replay_cannot_reproject_unmarked_historical_event(tmp_path, monkeypatch):
    from contextlib import closing

    from app.event_fabric import EventFabric

    fabric = EventFabric(str(tmp_path / "events.db"))
    event = {
        "schema_version": "1.0.0",
        "event_id": "legacy-transport-replay",
        "event_type": "velyqua.observation.recorded",
        "source": "velyqua",
        "occurred_at": "2026-12-06T00:00:00Z",
        "correlation_id": "legacy-replay-synthetic",
        "subject_id": None,
        "evidence_level": "E1",
        "provenance": ["synthetic-fixture"],
        "payload": {"synthetic": True},
    }

    def interrupted(_event):
        raise RuntimeError("synthetic interruption")

    with monkeypatch.context() as failure:
        failure.setattr(fabric, "project", interrupted)
        with pytest.raises(RuntimeError):
            fabric.ingest(event)
    with closing(fabric.connect()) as db, db:
        db.execute("delete from portfolio_recovery_v1 where event_id=?", (event["event_id"],))
    # Simulate the original projector's random episode ID and missing receipt.
    fabric.memory.record_episode(
        event_type="portfolio." + event["event_type"],
        content={
            "event_id": event["event_id"],
            "payload": event["payload"],
            "provenance": event["provenance"],
            "evidence_level": event["evidence_level"],
        },
        source="portfolio:" + event["source"],
        salience=0.25,
    )

    with pytest.raises(ValueError, match="historical event requires explicit reconciliation"):
        fabric.ingest(event)
    assert fabric.recover_pending()["attempted"] == 0
    assert len(fabric.memory.recent_episodes()) == 1
    with closing(fabric.connect()) as db:
        assert db.execute("select count(*) from event_projections").fetchone()[0] == 0

    # A fully projected historical row can still be acknowledged on exact replay.
    complete = dict(event, event_id="legacy-completed-replay")
    assert fabric.ingest(complete)["projected"]
    with closing(fabric.connect()) as db, db:
        db.execute("delete from portfolio_recovery_v1 where event_id=?", (complete["event_id"],))
    receipt = fabric.ingest(complete)
    assert receipt["projected"] and not receipt["inserted"]
    assert all(item["replayed"] for item in receipt["projections"])
    assert len(fabric.memory.recent_episodes()) == 2
