"""Failure injection in disposable queues; no production workers or inference."""

from asyncio import CancelledError
import ast
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import json
import os
from pathlib import Path
import time

import pytest

from app.execution_diagnostics import failure_details
from app.job_queue import JobQueue, Provider, QueuePolicy, WorkerPool
from app.observability import record_counter, record_duration, span

MODEL = Provider("fixture", "local", "fixture-model", 1024, 0, 1)


@pytest.fixture(autouse=True)
def no_live_guardian(monkeypatch):
    monkeypatch.delenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", raising=False)


def events(queue, job):
    with queue.connect() as db:
        return [
            json.loads(r[0])
            for r in db.execute(
                "SELECT details_json FROM compute_events WHERE job_id=? AND event_type='execution_failure' ORDER BY created_at",
                (job["id"],),
            )
        ]


def test_execution_value_error_terminalizes_and_records_full_message_chain_and_stage(tmp_path):
    queue = JobQueue(tmp_path / "queue.db", QueuePolicy(coordinated=True))
    job = queue.submit(agent="a17", prompt="fixture", model="fixture-model", max_retries=0)

    def fail(current, provider):
        pool.stop_event.set()
        queue.transition(current["id"], "MODEL_LOADING")
        queue.update_progress(current["id"], "retained partial output")
        try:
            raise KeyError("private-path Bearer fixture-secret")
        except KeyError as cause:
            raise ValueError("private request text") from cause

    pool = WorkerPool(queue, [MODEL], fail)
    pool._run("fixture-worker")
    result = queue.get(job["id"])
    assert result["status"] == "failed" and result["error"] == "LOCAL_EXECUTION_FAILED"
    assert result["local_inflight"] == 0
    assert result["result"] == "retained partial output"
    diagnostics = events(queue, job)
    assert len(diagnostics) == 1 and diagnostics[0]["stage"] == "MODEL_LOADING"
    assert [c["class"] for c in diagnostics[0]["cause_chain"]] == ["ValueError", "KeyError"]
    assert diagnostics[0]["message_recorded"] is True
    assert "private request text" in diagnostics[0]["message"]
    assert diagnostics[0]["message_truncated"] is False


def test_retry_is_bounded_and_reuses_the_original_idempotent_job(tmp_path):
    queue = JobQueue(tmp_path / "queue.db", QueuePolicy())
    job = queue.submit(
        agent="a17", prompt="fixture", model="fixture-model", max_retries=1, idempotency_key="same-request"
    )
    executed = []

    def fail(current, provider):
        executed.append(current["id"])
        if len(executed) == 2:
            pool.stop_event.set()
        raise ValueError("malformed synthetic model chunk")

    pool = WorkerPool(queue, [MODEL], fail)
    pool._run("fixture-worker")
    assert queue.get(job["id"])["status"] == "failed"
    assert executed == [job["id"], job["id"]]
    repeated = queue.submit(
        agent="a17", prompt="fixture", model="fixture-model", max_retries=1, idempotency_key="same-request"
    )
    assert repeated["id"] == job["id"] and len(queue.list()) == 1 and len(events(queue, job)) == 2


def test_cancelled_coroutine_is_recorded_and_does_not_create_an_automatic_retry(tmp_path):
    queue = JobQueue(tmp_path / "queue.db", QueuePolicy())
    job = queue.submit(agent="a17", prompt="fixture", model="fixture-model", max_retries=2)

    def cancel(current, provider):
        pool.stop_event.set()
        raise CancelledError("untrusted cancellation detail")

    pool = WorkerPool(queue, [MODEL], cancel)
    pool._run("fixture-worker")
    assert queue.get(job["id"])["status"] == "failed"
    assert events(queue, job)[0]["reason_code"] == "EXECUTION_CANCELLED"


def test_direct_executor_execution_value_error_is_not_mistaken_for_terminal_state(tmp_path):
    queue = JobQueue(tmp_path / "queue.db", QueuePolicy())
    job = queue.submit(agent="a17", prompt="fixture", model="fixture-model", max_retries=0)

    def fail(current, provider):
        queue.update_progress(current["id"], "retained direct partial")
        raise ValueError("private malformed response")

    source = Path(__file__).resolve().parents[1] / "app" / "compute_queue_api.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_run_direct")
    namespace = {
        "queue": queue,
        "providers": lambda: [MODEL],
        "_execute": fail,
        "time": time,
        "span": span,
        "ThreadPoolExecutor": ThreadPoolExecutor,
        "FutureTimeout": FutureTimeout,
        "CancelledError": CancelledError,
        "record_counter": record_counter,
        "record_duration": record_duration,
        "_publish_completed_job": None,
        "DATA": tmp_path,
        "os": os,
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), "exec"), namespace)
    namespace["_run_direct"](job["id"])
    assert queue.get(job["id"])["status"] == "failed"
    assert queue.get(job["id"])["result"] == "retained direct partial"
    assert events(queue, job)[0]["exception_class"] == "ValueError"


def test_reason_codes_are_fixed_and_unknown_permission_messages_are_openly_recorded():
    known = failure_details(
        PermissionError("Measured Compute Profile memory reserve reached; local inference held"),
        stage="MODEL_LOADING",
        provider_kind="local",
    )
    assert known["reason_code"] == "MEMORY_ADMISSION_RESERVE"
    private = failure_details(PermissionError("/private/credential?token=fixture-secret"))
    assert private["reason_code"] == "UNCLASSIFIED_EXECUTION_FAILURE"
    assert private["message_recorded"] is True
    assert "fixture-secret" in private["message"]


def test_direct_admission_executes_the_same_provider_snapshot(tmp_path):
    queue = JobQueue(tmp_path / "queue.db", QueuePolicy())
    job = queue.submit(agent="a17", prompt="fixture", model="fixture-model", max_retries=0)
    reads, executed = [], []

    def available():
        reads.append(True)
        if len(reads) != 1:
            raise RuntimeError("catalogue changed")
        return [MODEL]

    def execute(current, provider):
        executed.append((current["id"], provider))
        return {"result": "fixture complete"}

    source = Path(__file__).resolve().parents[1] / "app" / "compute_queue_api.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_run_direct")
    namespace = {
        "queue": queue, "providers": available, "_execute": execute,
        "time": time, "span": span, "ThreadPoolExecutor": ThreadPoolExecutor,
        "FutureTimeout": FutureTimeout, "CancelledError": CancelledError,
        "record_counter": record_counter, "record_duration": record_duration,
        "_publish_completed_job": None, "DATA": tmp_path, "os": os,
    }
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), "exec"), namespace)
    namespace["_run_direct"](job["id"])
    assert reads == [True]
    assert executed == [(job["id"], MODEL)]
    assert queue.get(job["id"])["status"] == "completed"


def test_worker_recovers_automatically_after_transient_admission_error(tmp_path, monkeypatch):
    queue = JobQueue(tmp_path / "queue.db", QueuePolicy())
    job = queue.submit(agent="a17", prompt="fixture", model="fixture-model", max_retries=0)
    original = queue.recover_expired
    attempts, executed, observed = [], [], []

    def recover():
        attempts.append(True)
        if len(attempts) == 1:
            raise OSError("private fixture diagnostic")
        return original()

    def execute(current, provider):
        executed.append(current["id"])
        pool.stop_event.set()
        return {"result": "recovered automatically"}

    def metric(name, count, attributes):
        observed.append((name, count, attributes))

    monkeypatch.setattr(queue, "recover_expired", recover)
    monkeypatch.setattr("app.job_queue.record_counter", metric)
    pool = WorkerPool(queue, [MODEL], execute)
    pool._run("fixture-worker")
    assert len(attempts) == 2
    assert executed == [job["id"]]
    assert queue.get(job["id"])["status"] == "completed"
    assert queue.get(job["id"])["attempts"] == 1
    assert ("orqevia.queue.admission_failures", 1, {"component": "compute-queue", "mode": "worker"}) in observed


@pytest.mark.parametrize("mode", ["worker", "direct"])
def test_external_timeout_releases_slot_only_after_executor_context_exits(tmp_path, monkeypatch, mode):
    queue = JobQueue(
        tmp_path / "queue.db",
        QueuePolicy(
            global_concurrency=2, cloud_concurrency=1, cloud_wait_seconds=0,
            max_job_cost_usd=1, daily_cost_ceiling_usd=1,
        ),
    )
    provider = Provider("fixture-cloud", "cloud", "fixture-model", 0, 0, 2, 1, 1, 16)

    def submit(agent):
        return queue.submit(
            agent=agent, prompt="fixture", model="fixture-model",
            allow_cloud=True, data_classification="CLOUD_PERMITTED",
            preferred_provider=provider.name, max_cost_usd=1, max_retries=2,
        )

    first, second = submit("a02"), submit("a17")
    observed = []

    class TimeoutExecutor:
        def __init__(self, max_workers):
            assert max_workers == 1

        def __enter__(self):
            return self

        def submit(self, fn, job, selected):
            assert job["id"] == first["id"] and selected == provider
            return self

        def result(self, timeout):
            raise FutureTimeout("synthetic deadline")

        def __exit__(self, *args):
            # The real executor would wait for its thread to stop here.
            during_cleanup = queue.get(first["id"])
            observed.append((
                during_cleanup["status"], during_cleanup["cloud_inflight"],
                during_cleanup["actual_cost_usd"], queue.claim("other", [provider]),
            ))
            if mode == "worker":
                pool.stop_event.set()

    def never_execute(*args):
        raise AssertionError("The fixture must not invoke a provider")

    if mode == "worker":
        monkeypatch.setattr("app.job_queue.ThreadPoolExecutor", TimeoutExecutor)
        pool = WorkerPool(queue, [provider], never_execute)
        pool._run("fixture-worker")
    else:
        source = Path(__file__).resolve().parents[1] / "app" / "compute_queue_api.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_run_direct")
        namespace = {
            "queue": queue, "providers": lambda: [provider], "_execute": never_execute,
            "time": time, "span": span, "ThreadPoolExecutor": TimeoutExecutor,
            "FutureTimeout": FutureTimeout, "CancelledError": CancelledError,
            "record_counter": record_counter, "record_duration": record_duration,
            "_publish_completed_job": None, "DATA": tmp_path, "os": os,
        }
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), "exec"), namespace)
        namespace["_run_direct"](first["id"])

    assert observed == [("failed", 1, None, None)]
    settled = queue.get(first["id"])
    assert settled["status"] == "failed"
    assert settled["error"] == "EXTERNAL_EXECUTION_TIMEOUT"
    assert settled["cloud_inflight"] == 0 and settled["actual_cost_usd"] is None
    assert settled["attempts"] == 1
    assert queue.metrics()["daily_spend_usd"] == settled["estimated_cost_usd"]
    assert queue.claim("other", [provider])["id"] == second["id"]
