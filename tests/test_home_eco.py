"""Isolated patient scheduling tests; no production DB or model requests."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import threading
import time
from types import SimpleNamespace

import pytest

from app.agent_registry import registered_agent_ids
from app.home_eco import ExecutionBudget
from app.job_queue import JobQueue, Provider, QueuePolicy, WorkerPool


MODEL = Provider("ollama-deep", "local", "gemma3:12b", 32768, 0, 1)


def queue_at(path, **changes):
    policy = replace(QueuePolicy(coordinated=True, global_concurrency=1), **changes)
    return JobQueue(path, policy)


def submit(queue, agent="a17", **kw):
    return queue.submit(
        agent=agent, prompt="Isolated deterministic executor fixture", model="gemma3:12b", max_retries=0, **kw
    )


def test_independent_queue_connections_share_one_physical_slot(tmp_path):
    first = queue_at(tmp_path / "jobs.db")
    second = queue_at(tmp_path / "jobs.db")
    a = submit(first)
    b = submit(first, "a18")
    claims = []
    barrier = threading.Barrier(2)

    def claim(queue):
        barrier.wait()
        claims.append(queue.claim("independent", [MODEL]))

    threads = [threading.Thread(target=claim, args=(q,)) for q in (first, second)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    assert all(not t.is_alive() for t in threads)
    assert sum(x is not None for x in claims) == 1
    assert sorted(first.get(j["id"])["status"] for j in (a, b)) == ["queued", "running"]
    assert first.metrics()["actual_local_slot_owners"] == 1


def test_named_dispatch_cannot_bypass_priority_or_single_slot(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    background = submit(queue, priority="background")
    interactive = submit(queue, "a18", priority="high")
    assert queue.claim_direct(background["id"], [MODEL]) is None
    assert queue.claim("worker", [MODEL])["id"] == interactive["id"]
    assert queue.get(background["id"])["lifecycle_state"] == "QUEUED"


def test_aged_background_work_eventually_outranks_interactive(tmp_path):
    queue = queue_at(tmp_path / "jobs.db", starvation_interval_seconds=1)
    old = submit(queue, priority="background")
    submit(queue, "a18", priority="critical")
    with queue.connect() as db:
        db.execute(
            "UPDATE compute_jobs SET created_at=? WHERE id=?",
            ((datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat(), old["id"]),
        )
    assert queue.claim("worker", [MODEL])["id"] == old["id"]


def test_idempotency_replay_still_works_when_queue_is_full(tmp_path):
    queue = queue_at(tmp_path / "jobs.db", max_waiting_jobs=1)
    original = submit(queue, idempotency_key="same-owned-task")
    assert submit(queue, idempotency_key="same-owned-task")["id"] == original["id"]
    with pytest.raises(ValueError, match="INFERENCE_QUEUE_FULL"):
        submit(queue, "a18")
    assert len(queue.list()) == 1


def test_queue_wait_does_not_consume_patient_execution_budget(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    job = submit(queue, priority="background", timeout_seconds=1800)
    with queue.connect() as db:
        timing = json.loads(queue.get(job["id"])["timings_json"])
        timing["queued_at"] -= 7200
        db.execute("UPDATE compute_jobs SET timings_json=? WHERE id=?", (json.dumps(timing), job["id"]))
    claimed = queue.claim("worker", [MODEL])
    assert claimed["lifecycle_state"] == "ADMITTED"
    timing = json.loads(claimed["timings_json"])
    assert timing["queue_wait_seconds"] >= 7200
    assert ExecutionBudget.for_job(claimed).active == 1800
    assert claimed["lease_until"] > time.time() + 1800


def test_legacy_submission_without_timing_records_real_wait_from_creation(tmp_path):
    legacy = JobQueue(tmp_path / "jobs.db", QueuePolicy(coordinated=False))
    job = submit(legacy, timeout_seconds=1800)
    with legacy.connect() as db:
        created = (datetime.now(timezone.utc) - timedelta(seconds=463)).isoformat()
        db.execute("UPDATE compute_jobs SET created_at=? WHERE id=?", (created, job["id"]))
    queue = queue_at(tmp_path / "jobs.db")
    claimed = queue.claim("worker", [MODEL])
    timing = json.loads(claimed["timings_json"])
    assert 463 <= timing["queue_wait_seconds"] < 470
    assert timing["queue_wait_source"] == "JOB_CREATED_AT"
    assert timing["budget"]["active"] == 1800


def test_cancelled_http_request_holds_slot_until_cleanup(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    active = submit(queue)
    submit(queue, "a18")
    queue.claim("worker", [MODEL])
    queue.cancel(active["id"])
    assert queue.claim("other-process", [MODEL]) is None
    assert queue.get(active["id"])["lifecycle_state"] == "CANCELLED"
    queue.settle_local(active["id"])
    assert queue.claim("other-process", [MODEL]) is not None


def test_patient_stream_reports_real_phase_and_usage(monkeypatch):
    import app.direct_stream as stream

    phases = []

    class Response:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            yield json.dumps({"message": {"content": "correct"}})
            yield json.dumps(
                {
                    "message": {"content": ""},
                    "done": True,
                    "eval_count": 2,
                    "prompt_eval_count": 3,
                    "load_duration": 1000000000,
                    "prompt_eval_duration": 2000000000,
                    "eval_duration": 4000000000,
                }
            )

    class Client(Response):
        def __init__(self, *args, **kwargs):
            pass

        def stream(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(stream.httpx, "AsyncClient", Client)
    settings = SimpleNamespace(
        ollama_base_url="http://isolated-fixture", keep_alive="2m", context_tokens=8192, max_output_tokens=4096
    )
    job = {"prompt": "fixture", "timeout_seconds": 1800, "priority": 10, "lifecycle_state": "ADMITTED"}
    result = asyncio.run(
        stream.infer(job, MODEL, settings=settings, capacity=lambda _: None, options=lambda: {}, stage=phases.append)
    )
    assert phases == ["MODEL_LOADING", "INFERENCING", "POSTPROCESSING"]
    assert result["result"] == "correct"
    assert result["timing_metrics"]["tokens_per_second"] == 0.5
    assert result["timing_metrics"]["model_load_seconds"] == 1
    assert result["timing_metrics"]["prompt_evaluation_seconds"] == 2


def test_progressing_stream_does_not_reapply_ram_admission_after_model_loading(monkeypatch):
    import app.direct_stream as stream

    admissions = []

    def admit(model):
        admissions.append(model)
        if len(admissions) > 1:
            raise PermissionError("Measured Compute Profile memory reserve reached; local inference held")

    class Response:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            yield json.dumps({"message": {"content": "one "}})
            yield json.dumps({"message": {"content": "two"}})
            yield json.dumps({"message": {"content": ""}, "done": True, "eval_count": 2, "prompt_eval_count": 1})

    class Client(Response):
        def __init__(self, *args, **kwargs):
            pass

        def stream(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(stream.httpx, "AsyncClient", Client)
    settings = SimpleNamespace(
        ollama_base_url="http://isolated-fixture", keep_alive="2m", context_tokens=8192, max_output_tokens=4096
    )
    job = {"prompt": "fixture", "timeout_seconds": 1800, "priority": 10, "lifecycle_state": "ADMITTED"}
    result = asyncio.run(stream.infer(job, MODEL, settings=settings, capacity=admit, options=lambda: {}))
    assert result["result"] == "one two" and admissions == [MODEL.model]


def test_expired_worker_recovery_keeps_original_job_and_bounded_retries(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    job = queue.submit(agent="a17", prompt="fixture", model="gemma3:12b", max_retries=1)
    queue.claim("dead-worker", [MODEL])
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time() - 1, job["id"]))
    restarted = queue_at(tmp_path / "jobs.db")
    assert restarted.recover_expired() == 1
    assert restarted.get(job["id"])["lifecycle_state"] == "SETTLEMENT_REQUIRED"
    assert restarted.claim("replacement", [MODEL]) is None
    assert restarted.metrics()["actual_local_slot_owners"] == 1
    with pytest.raises(ValueError, match="exact execution attempt"):
        restarted.settle_local(job["id"])
    queue.settle_local(job["id"], expected_attempt=1)
    recovered = restarted.claim("replacement", [MODEL])
    assert recovered["id"] == job["id"] and recovered["attempts"] == 2
    restarted.finish(job["id"], result="recovered correctly")
    assert restarted.get(job["id"])["lifecycle_state"] == "COMPLETED"


def test_retry_without_artificial_delay_keeps_bounded_attempts(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    job = queue.submit(agent="a17", prompt="fixture", model="gemma3:12b", max_retries=1)
    queue.claim("worker", [MODEL])
    queue.finish(job["id"], error="TRANSIENT_LOCAL_FAILURE")
    retried = queue.claim("worker", [MODEL])
    assert retried["id"] == job["id"] and retried["attempts"] == 2
    queue.finish(job["id"], error="TRANSIENT_LOCAL_FAILURE")
    assert queue.claim("worker", [MODEL]) is None


def test_resource_observation_uses_measured_profile_reserve(tmp_path, monkeypatch):
    import pathlib

    from app import compute_profile
    from app.home_eco import resource_observation

    real_read_text = pathlib.Path.read_text

    def fake_meminfo(self, *args, **kwargs):
        if self.as_posix() == "/proc/meminfo":
            return "MemTotal: 32000000 kB\nMemAvailable: 8000000 kB\n"
        return real_read_text(self, *args, **kwargs)

    monkeypatch.setattr(pathlib.Path, "read_text", fake_meminfo)
    monkeypatch.setattr(
        compute_profile,
        "runtime_compute_profile",
        lambda: {"minimum_available_mib": 1799},
    )
    monkeypatch.delenv("ORQEVIA_HOME_ECO_MIN_AVAILABLE_MIB", raising=False)
    observation = resource_observation()
    assert observation["minimum_available_mib"] == 1799
    assert observation["admission"] in {"AVAILABLE", "WAITING_FOR_CAPACITY"}


@pytest.mark.parametrize("agent", registered_agent_ids(include_orchestrator=False))
def test_all_registered_agents_dispatch_execute_persist_and_observe(tmp_path, agent):
    # An actual deterministic tool executor exercises the whole scheduler path.
    # This is not represented as model inference or role-competence acceptance.
    queue = queue_at(tmp_path / "jobs.db")
    job = submit(queue, agent, priority="background", timeout_seconds=1800)
    pool = WorkerPool(queue, [MODEL], lambda _job, _provider: {"result": json.dumps({"sum": 2 + 3})})
    try:
        pool.start()
        deadline = time.monotonic() + 5
        while queue.get(job["id"])["status"] not in ("completed", "failed") and time.monotonic() < deadline:
            time.sleep(0.01)
    finally:
        pool.stop()
    result = queue.get(job["id"])
    assert result["status"] == "completed"
    assert json.loads(result["result"]) == {"sum": 5}
    assert result["lifecycle_state"] == "COMPLETED"
    assert result["local_inflight"] == 0
    with queue.connect() as db:
        events = [
            json.loads(r[0])
            for r in db.execute(
                "SELECT details_json FROM compute_events WHERE job_id=? AND event_type='lifecycle'", (job["id"],)
            )
        ]
    assert "ADMITTED" in {x["phase"] for x in events}
    assert "COMPLETED" in {x["phase"] for x in events}


def test_recovered_attempt_rejects_stale_output_and_cleanup_across_connections(tmp_path):
    original = queue_at(tmp_path / "jobs.db")
    job = original.submit(
        agent="a17", prompt="isolated recovery fixture", model=MODEL.model,
        max_retries=1, idempotency_key="fenced-recovery",
    )
    old = original.claim("old-worker", [MODEL])
    assert old["attempts"] == 1
    with original.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time() - 1, job["id"]))
    replacement = queue_at(tmp_path / "jobs.db")
    assert replacement.recover_expired() == 1
    assert replacement.claim("replacement", [MODEL]) is None
    original.settle_local(job["id"], expected_attempt=1)
    fresh = replacement.claim("replacement", [MODEL])
    assert fresh["id"] == old["id"] and fresh["attempts"] == 2
    replacement.transition(job["id"], "INFERENCING", expected_attempt=2)
    assert replacement.update_progress(job["id"], "fresh progress", expected_attempt=2)
    before = replacement.get(job["id"])

    assert not original.update_progress(job["id"], "obsolete output", expected_attempt=1)
    original.transition(job["id"], "PERSISTING", expected_attempt=1)
    original.abort(job["id"], "STALE_TIMEOUT", expected_attempt=1)
    original.settle_local(job["id"], expected_attempt=1)
    with pytest.raises(ValueError, match="stale execution attempt"):
        original.finish(job["id"], result="obsolete result", expected_attempt=1)
    assert replacement.get(job["id"]) == before
    assert replacement.metrics()["actual_local_slot_owners"] == 1

    replacement.finish(job["id"], result="verified fixture result", expected_attempt=2)
    repeated = replacement.submit(
        agent="a17", prompt="isolated recovery fixture", model=MODEL.model,
        max_retries=1, idempotency_key="fenced-recovery",
    )
    assert repeated["id"] == job["id"]
    assert repeated["result"] == "verified fixture result"
    assert repeated["status"] == "completed" and repeated["attempts"] == 2
    assert replacement.metrics()["actual_local_slot_owners"] == 0
    assert len(replacement.list()) == 1
    with replacement.connect() as db:
        assert db.execute(
            "SELECT count(*) FROM compute_events WHERE job_id=? AND event_type='completed'", (job["id"],)
        ).fetchone()[0] == 1


def test_worker_pool_restart_preserves_draining_thread_ownership(tmp_path, monkeypatch):
    queue = queue_at(tmp_path / "jobs.db")
    pool = WorkerPool(queue, [MODEL], lambda job, provider: {"result": "fixture"})
    created = []

    class FixtureThread:
        def __init__(self, **kwargs):
            self.alive = False
            created.append(self)

        def start(self):
            self.alive = True

        def is_alive(self):
            return self.alive

        def join(self, timeout):
            assert timeout == 3

    monkeypatch.setattr("app.job_queue.threading.Thread", FixtureThread)
    pool.start()
    initial = list(pool.threads)
    assert len(initial) == 2
    pool.stop()
    assert pool.stop_event.is_set()
    assert pool.threads == initial
    pool.start()
    assert created == initial
    assert pool.stop_event.is_set()

    for thread in initial:
        thread.alive = False
    pool.start()
    assert len(created) == 4
    assert pool.threads == created[2:]
    assert not pool.stop_event.is_set()


def test_cancelled_expired_lease_keeps_slot_until_executor_settles(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    active = submit(queue)
    submit(queue, "a18")
    queue.claim("worker", [MODEL])
    queue.cancel(active["id"])
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time()-1, active["id"]))
    restarted = queue_at(tmp_path / "jobs.db")
    restarted.recover_expired()
    assert restarted.metrics()["actual_local_slot_owners"] == 1
    assert restarted.claim("replacement", [MODEL]) is None
    restarted.settle_local(active["id"], expected_attempt=2)
    assert restarted.claim("replacement", [MODEL]) is None
    queue.settle_local(active["id"], expected_attempt=1)
    assert restarted.claim("replacement", [MODEL]) is not None


def test_workflow_restart_does_not_requeue_live_local_owner(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    active = submit(queue)
    queue.claim("worker", [MODEL])
    restarted = queue_at(tmp_path / "jobs.db")
    assert restarted.requeue_orphaned_local([active["id"]]) == 0
    assert restarted.get(active["id"])["status"] == "running"
    assert restarted.metrics()["actual_local_slot_owners"] == 1


@pytest.mark.parametrize("wire_bound", [False, True])
def test_request_completion_is_attempt_bound_and_does_not_settle_ownership(tmp_path, wire_bound):
    queue = queue_at(tmp_path / "jobs.db")
    active = submit(queue)
    submit(queue, "a18")
    claimed = queue.claim("worker", [MODEL])
    receipt = {"route": "/api/chat", "request_payload_sha256": "a" * 64}
    if wire_bound:
        receipt["request_wire_sha256"] = "c" * 64
    assert not queue.record_local_request_completion(active["id"], MODEL.name, receipt, expected_attempt=1)
    assert queue.record_local_request_dispatch(active["id"], MODEL.name, receipt, expected_attempt=1)
    assert not queue.record_local_request_dispatch(active["id"], MODEL.name, receipt, expected_attempt=1)
    assert not queue.record_local_request_completion(active["id"], MODEL.name, receipt, expected_attempt=2)
    assert not queue.record_local_request_completion(active["id"], "wrong-provider", receipt, expected_attempt=1)
    if wire_bound:
        assert not queue.record_local_request_completion(
            active["id"], MODEL.name, {**receipt, "request_wire_sha256": "d" * 64}, expected_attempt=1
        )
        assert not queue.record_local_request_completion(
            active["id"], MODEL.name, {"route": "/api/chat", "request_payload_sha256": "a" * 64}, expected_attempt=1
        )
    assert queue.record_local_request_completion(active["id"], MODEL.name, receipt, expected_attempt=claimed["attempts"])
    assert queue.record_local_request_completion(active["id"], MODEL.name, receipt, expected_attempt=1)
    assert not queue.record_local_request_completion(
        active["id"], MODEL.name, {**receipt, "request_payload_sha256": "b" * 64}, expected_attempt=1
    )
    assert queue.metrics()["actual_local_slot_owners"] == 1
    assert queue.claim("replacement", [MODEL]) is None
    with queue.connect() as db:
        rows = db.execute(
            "SELECT details_json FROM compute_events WHERE job_id=? AND event_type='local_request_completed'",
            (active["id"],),
        ).fetchall()
    assert len(rows) == 1
    assert json.loads(rows[0][0]) == {
        **receipt, "attempt": 1, "scope": "REQUEST_RESPONSE_OBSERVED", "backend_wide_quiescence": False,
    }
    queue.finish(active["id"], result="fixture", expected_attempt=1)
    assert queue.claim("replacement", [MODEL]) is not None


@pytest.mark.parametrize("cancelled", [False, True])
def test_dispatched_without_response_retains_guarded_slot(tmp_path, cancelled):
    queue = queue_at(tmp_path / "jobs.db")
    active = submit(queue)
    submit(queue, "a18")
    queue.claim("worker", [MODEL])
    receipt = {"route": "/api/chat", "request_payload_sha256": "a" * 64}
    assert queue.record_local_request_dispatch(active["id"], MODEL.name, receipt, expected_attempt=1)
    if cancelled:
        queue.cancel(active["id"])
    result = queue.finish(active["id"], error="transport disconnected", expected_attempt=1)
    assert result["status"] == ("cancelled" if cancelled else "failed")
    assert result["lifecycle_state"] == "SETTLEMENT_REQUIRED"
    queue.settle_local(active["id"], expected_attempt=1)
    restarted = queue_at(tmp_path / "jobs.db")
    assert restarted.metrics()["actual_local_slot_owners"] == 1
    assert restarted.claim("replacement", [MODEL]) is None


def test_completed_dispatch_allows_client_settlement(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    active = submit(queue)
    submit(queue, "a18")
    queue.claim("worker", [MODEL])
    receipt = {"route": "/api/chat", "request_payload_sha256": "a" * 64}
    assert queue.record_local_request_dispatch(active["id"], MODEL.name, receipt, expected_attempt=1)
    assert not queue.record_local_request_completion(
        active["id"], MODEL.name, {**receipt, "request_payload_sha256": "b" * 64}, expected_attempt=1)
    assert queue.record_local_request_completion(active["id"], MODEL.name, receipt, expected_attempt=1)
    queue.finish(active["id"], result="fixture", expected_attempt=1)
    assert queue.claim("replacement", [MODEL]) is not None


def test_expired_dispatched_request_is_not_a_runnable_retry(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    job = queue.submit(agent="a17", prompt="fixture", model=MODEL.model, max_retries=1)
    queue.claim("worker", [MODEL])
    receipt = {"route": "/api/chat", "request_payload_sha256": "a" * 64}
    assert queue.record_local_request_dispatch(job["id"], MODEL.name, receipt, expected_attempt=1)
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time()-1, job["id"]))
    restarted = queue_at(tmp_path / "jobs.db")
    assert restarted.recover_expired() == 1
    assert restarted.get(job["id"])["status"] == "failed"
    assert restarted.get(job["id"])["lifecycle_state"] == "SETTLEMENT_REQUIRED"
    assert restarted.metrics()["oldest_queued_at"] is None
    assert restarted.metrics()["local_settlement_required"] == 1
    assert restarted.claim("replacement", [MODEL]) is None
    before = restarted.get(job["id"])
    restarted.settle_local(job["id"], expected_attempt=1)
    assert restarted.get(job["id"]) == before
    with restarted.connect() as db:
        assert db.execute(
            "SELECT count(*) FROM compute_events WHERE job_id=? AND event_type='local_backend_settlement_required'",
            (job["id"],),
        ).fetchone()[0] == 1


@pytest.mark.parametrize("late_completion", [False, True])
def test_abandoned_completed_request_recovers_capacity_without_replay(tmp_path, late_completion):
    queue = queue_at(tmp_path / "jobs.db")
    job = queue.submit(agent="a17", prompt="fixture", model=MODEL.model, max_retries=1)
    other = submit(queue, "a18")
    assert queue.claim("worker", [MODEL])["id"] == job["id"]
    receipt = {"route": "/api/chat", "request_payload_sha256": "a" * 64}
    assert queue.record_local_request_dispatch(job["id"], MODEL.name, receipt, expected_attempt=1)
    if not late_completion:
        assert queue.record_local_request_completion(job["id"], MODEL.name, receipt, expected_attempt=1)
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time()-1, job["id"]))
    restarted = queue_at(tmp_path / "jobs.db")
    assert restarted.recover_expired() == 1
    if late_completion:
        assert restarted.claim("replacement", [MODEL]) is None
        assert queue.record_local_request_completion(job["id"], MODEL.name, receipt, expected_attempt=1)
        assert restarted.recover_expired() == 1
    assert restarted.get(job["id"])["status"] == "failed"
    assert restarted.get(job["id"])["attempts"] == 1
    assert restarted.metrics()["actual_local_slot_owners"] == 0
    assert restarted.recover_expired() == 0
    assert restarted.claim("replacement", [MODEL])["id"] == other["id"]
    with restarted.connect() as db:
        rows = db.execute(
            "SELECT details_json FROM compute_events WHERE job_id=? AND event_type='local_request_reconciled'",
            (job["id"],),
        ).fetchall()
    assert len(rows) == 1
    assert json.loads(rows[0][0]) == {
        "attempt": 1, "scope": "COMPLETED_REQUEST_ONLY", "backend_wide_quiescence": False,
        "result_success_inferred": False, "replay_authorized": False,
    }


def test_expired_request_with_conflicting_completion_stays_held(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    job = queue.submit(agent="a17", prompt="fixture", model=MODEL.model, max_retries=1)
    assert queue.claim("worker", [MODEL])
    receipt = {"route": "/api/chat", "request_payload_sha256": "a" * 64}
    assert queue.record_local_request_dispatch(job["id"], MODEL.name, receipt, expected_attempt=1)
    assert queue.record_local_request_completion(job["id"], MODEL.name, receipt, expected_attempt=1)
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time()-1, job["id"]))
        db.execute("""UPDATE compute_events SET details_json=json_set(details_json,'$.request_payload_sha256',?)
            WHERE job_id=? AND event_type='local_request_completed'""", ("b"*64, job["id"]))
    assert queue.recover_expired() == 1
    assert queue.metrics()["actual_local_slot_owners"] == 1
    assert queue.recover_expired() == 0


def test_expired_fenced_pre_dispatch_attempt_can_recover_without_old_executor(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    job = queue.submit(agent="a17", prompt="fixture", model=MODEL.model, max_retries=1)
    assert queue.claim("worker", [MODEL])["attempts"] == 1
    assert queue.enter_local_dispatch_protocol(job["id"], MODEL.name, expected_attempt=1)
    assert not queue.enter_local_dispatch_protocol(job["id"], MODEL.name, expected_attempt=1)
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time()-1, job["id"]))
    restarted = queue_at(tmp_path / "jobs.db")
    assert restarted.recover_expired() == 1
    assert restarted.metrics()["actual_local_slot_owners"] == 0
    receipt = {"route": "/api/chat", "request_payload_sha256": "a" * 64}
    assert not queue.record_local_request_dispatch(job["id"], MODEL.name, receipt, expected_attempt=1)
    assert restarted.claim("replacement", [MODEL])["attempts"] == 2
    assert not queue.record_local_request_dispatch(job["id"], MODEL.name, receipt, expected_attempt=1)
    assert restarted.enter_local_dispatch_protocol(job["id"], MODEL.name, expected_attempt=2)
    assert restarted.record_local_request_dispatch(job["id"], MODEL.name, receipt, expected_attempt=2)
    assert restarted.record_local_request_completion(job["id"], MODEL.name, receipt, expected_attempt=2)
    restarted.finish(job["id"], result="fixture", expected_attempt=2)


def test_expired_fenced_attempt_with_dispatch_remains_held(tmp_path):
    queue = queue_at(tmp_path / "jobs.db")
    job = queue.submit(agent="a17", prompt="fixture", model=MODEL.model, max_retries=1)
    assert queue.claim("worker", [MODEL])
    assert queue.enter_local_dispatch_protocol(job["id"], MODEL.name, expected_attempt=1)
    receipt = {"route": "/api/chat", "request_payload_sha256": "a" * 64}
    assert queue.record_local_request_dispatch(job["id"], MODEL.name, receipt, expected_attempt=1)
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time()-1, job["id"]))
    assert queue.recover_expired() == 1
    assert queue.get(job["id"])["status"] == "failed"
    assert queue.metrics()["actual_local_slot_owners"] == 1
    assert queue.claim("replacement", [MODEL]) is None


@pytest.mark.parametrize("terminal", ["cancelled", "failed"])
def test_terminal_fenced_pre_dispatch_releases_capacity_without_replay(tmp_path, terminal):
    path = tmp_path / "jobs.db"
    queue = queue_at(path)
    job = queue.submit(agent="a17", prompt="fixture", model=MODEL.model, max_retries=1)
    other = submit(queue, "a18")
    assert queue.claim("worker", [MODEL])["id"] == job["id"]
    assert queue.enter_local_dispatch_protocol(job["id"], MODEL.name, expected_attempt=1)
    if terminal == "cancelled":
        queue.cancel(job["id"])
    else:
        queue.abort(job["id"], "fixture deadline", expected_attempt=1)
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time()-1, job["id"]))
    restarted = queue_at(path)
    assert restarted.recover_expired() == 1
    observed = restarted.get(job["id"])
    assert observed["status"] == terminal and observed["attempts"] == 1
    assert observed["local_inflight"] == 0
    assert restarted.metrics()["actual_local_slot_owners"] == 0
    receipt = {"route": "/api/chat", "request_payload_sha256": "a"*64}
    assert not queue.record_local_request_dispatch(job["id"], MODEL.name, receipt, expected_attempt=1)
    assert restarted.recover_expired() == 0
    assert restarted.claim("replacement", [MODEL])["id"] == other["id"]
    with restarted.connect() as db:
        rows = db.execute(
            "SELECT details_json FROM compute_events WHERE job_id=? AND event_type='local_pre_dispatch_reconciled'",
            (job["id"],),
        ).fetchall()
    assert len(rows) == 1
    assert json.loads(rows[0][0]) == {
        "attempt": 1, "scope": "NO_AUTHORIZED_REQUEST", "replay_authorized": False,
    }


def test_stream_progress_preserves_size_time_and_whitespace_thresholds(monkeypatch):
    import app.direct_stream as stream

    clock = [0.0]
    observed = []
    chunks = [
        (0.0, "  "),
        (0.1, "a"),
        (0.2, "x" * 119),
        (0.3, "y"),
        (0.4, ""),
        (0.8, "z"),
        (0.9, " "),
    ]

    class Response:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            for instant, content in chunks:
                clock[0] = instant
                yield json.dumps({"message": {"content": content}})
            yield json.dumps({"message": {"content": ""}, "done": True})

    class Client(Response):
        def __init__(self, *args, **kwargs):
            pass

        def stream(self, *args, **kwargs):
            return Response()

    monkeypatch.setattr(stream, "time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr(stream.httpx, "AsyncClient", Client)
    settings = SimpleNamespace(
        ollama_base_url="http://isolated-fixture", keep_alive="2m", context_tokens=8192, max_output_tokens=4096
    )
    job = {"prompt": "fixture", "timeout_seconds": 1800, "priority": 10, "lifecycle_state": "ADMITTED"}
    result = asyncio.run(
        stream.infer(job, MODEL, settings=settings, capacity=lambda _: None, options=lambda: {}, progress=observed.append)
    )
    assert observed == ["  a", "  a" + "x" * 119 + "y", "  a" + "x" * 119 + "yz"]
    assert result["result"] == "".join(content for _, content in chunks)
