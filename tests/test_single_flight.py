"""Offline contract tests; no provider, model invocation or production admission."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import hashlib
import json

import pytest

from app.job_queue import JobQueue, QueuePolicy
from app.single_flight import SingleFlightQueue


def submit(flight, consumer="first", **overrides):
    args = {
        "request": {"agent": "a02", "model": "fixture", "prompt": "synthetic"},
        "scope": "owner-fixture",
        "work_key": "work",
        "consumer_key": consumer,
        "model_digest": "sha256:" + "a" * 64,
        "prompt_version": "v1",
        "options": {"temperature": 0},
        "freshness_seconds": 60,
    }
    args.update(overrides)
    return flight.submit(**args)


@pytest.fixture
def flight(tmp_path):
    return SingleFlightQueue(JobQueue(tmp_path / "queue.db", QueuePolicy()))


def test_equivalent_consumers_share_one_queued_source(flight):
    a = submit(flight)
    b = submit(flight, "second")
    assert a["source_job_id"] == b["source_job_id"]
    assert a["consumer_id"] != b["consumer_id"]
    assert submit(flight) == a
    with flight.queue.connect() as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 1
    assert flight.metrics()["eligible_duplicate_calls_avoided"] == 0


def test_scope_independence_and_cancellation_are_distinct(flight):
    a = submit(flight)
    b = submit(flight, "second")
    isolated = submit(flight, "third", scope="another-owner")
    independent = submit(flight, "fourth", independent=True)
    assert len({a["source_job_id"], isolated["source_job_id"], independent["source_job_id"]}) == 3
    with pytest.raises(KeyError):
        flight.get(a["consumer_id"], scope="another-owner")
    with pytest.raises(KeyError):
        flight.cancel(a["consumer_id"], scope="another-owner")
    assert flight.cancel(a["consumer_id"], scope="owner-fixture")["status"] == "cancelled"
    assert flight.get(b["consumer_id"], scope="owner-fixture")["status"] == "queued"
    assert flight.cancel(b["consumer_id"], scope="owner-fixture")["status"] == "cancelled"
    assert flight.queue.get(a["source_job_id"])["status"] == "cancelled"


@pytest.mark.parametrize(
    "patch",
    [
        {"allow_cloud": True},
        {"allow_cloud": 0},
        {"external_execution": True},
        {"response_schema_order": "declared"},
        {"reservation_seconds": 30},
        {"before_admission": None},
        {"prompt": " "},
    ],
)
def test_unsupported_request_rejected_before_reservation(flight, patch):
    request = {"agent": "a02", "model": "fixture", "prompt": "synthetic", **patch}
    with pytest.raises(ValueError):
        submit(flight, request=request)
    assert flight.metrics()["accepted_consumers"] == 0


@pytest.mark.parametrize("options", [None, [], "temperature"])
def test_invalid_options_rejected_before_reservation(flight, options):
    with pytest.raises(ValueError, match="Actual inference options required"):
        submit(flight, options=options)
    assert flight.metrics()["accepted_consumers"] == 0


@pytest.mark.parametrize("now", [float("nan"), float("inf"), True, 10**400])
def test_invalid_clock_rejected_before_reservation(flight, now):
    flight.clock = lambda: now
    with pytest.raises(ValueError, match="Finite flight clock required"):
        submit(flight)
    assert flight.metrics()["accepted_consumers"] == 0


def test_cancelled_pending_flight_cannot_absorb_new_consumer(flight, monkeypatch):
    monkeypatch.setattr(flight, "_ensure_source", lambda _: None)
    a = submit(flight)
    flight.cancel(a["consumer_id"], scope="owner-fixture")
    b = submit(flight, "second")
    assert a["consumer_id"] != b["consumer_id"]
    assert flight.metrics()["physical_flights"] == 2


def test_rejected_source_drops_pending_payload(flight, monkeypatch):
    def reject(**kwargs):
        raise ValueError("invalid fixture")

    monkeypatch.setattr(flight.queue, "submit", reject)
    with pytest.raises(ValueError, match="invalid fixture"):
        submit(flight)
    with flight.queue.connect() as db:
        row = db.execute("SELECT state,request_json FROM compute_single_flights").fetchone()
        assert row["state"] == "FAILED"
        assert row["request_json"] is None


def test_last_consumer_cancellation_before_admission_inserts_no_job(flight, monkeypatch):
    original = flight.queue.submit

    def cancel_before_submit(**kwargs):
        with flight.queue.connect() as db:
            consumer = db.execute("SELECT id FROM compute_flight_consumers").fetchone()[0]
        flight.cancel(consumer, scope="owner-fixture")
        return original(**kwargs)

    monkeypatch.setattr(flight.queue, "submit", cancel_before_submit)
    result = submit(flight)
    assert result["status"] == "cancelled" and result["source_job_id"] is None
    with flight.queue.connect() as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 0
        assert db.execute("SELECT state,request_json FROM compute_single_flights").fetchone()[:] == ("CANCELLED", None)


def test_worker_sees_bound_source_at_first_visible_commit(flight, monkeypatch):
    from app.job_queue import Provider

    original = flight.queue.submit
    worker = JobQueue(flight.queue.db_path, flight.queue.policy)

    def claim_after_submit(**kwargs):
        job = original(**kwargs)
        with worker.connect() as db:
            bound = db.execute("SELECT source_job_id,state FROM compute_single_flights").fetchone()
            assert tuple(bound) == (job["id"], "ACTIVE")
        claimed = worker.claim("competing-worker", [Provider("fixture-local", "local", "fixture", 8192, 0, 1)])
        assert claimed["id"] == job["id"]
        return job

    monkeypatch.setattr(flight.queue, "submit", claim_after_submit)
    assert submit(flight)["status"] == "running"


def test_failure_before_binding_commit_rolls_back_and_reconciles(flight, monkeypatch):
    original = flight.queue._event

    def fail_binding(db, job_id, event, details):
        if event == "single_flight_source_bound":
            raise RuntimeError("synthetic transaction interruption")
        return original(db, job_id, event, details)

    with monkeypatch.context() as patch:
        patch.setattr(flight.queue, "_event", fail_binding)
        with pytest.raises(RuntimeError, match="synthetic transaction interruption"):
            submit(flight)
    with flight.queue.connect() as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM compute_submission_keys").fetchone()[0] == 0
        assert db.execute("SELECT state FROM compute_single_flights").fetchone()[0] == "PENDING"
    restarted = SingleFlightQueue(JobQueue(flight.queue.db_path, flight.queue.policy))
    assert restarted.reconcile() == 1
    first = submit(restarted)
    assert first["status"] == "queued" and first["source_job_id"]
    assert submit(restarted) == first
    with restarted.queue.connect() as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"priority": "critical"},
        {"max_cost_usd": 1.0},
        {"max_retries": False},
        {"timeout_seconds": 86400},
        {"response_schema_order": "declared", "response_format": "strict_json", "response_schema": {"type": "object"}},
    ],
)
def test_atomic_admission_rejects_changed_omitted_defaults(flight, monkeypatch, extra):
    ensure_source = flight._ensure_source
    monkeypatch.setattr(flight, "_ensure_source", lambda _: None)
    result = submit(flight)
    assert result["status"] == "pending"
    with flight.queue.connect(read_only=True) as db:
        flight_id = db.execute("SELECT id FROM compute_single_flights").fetchone()[0]
    request = {"agent": "a02", "model": "fixture", "prompt": "synthetic", "max_retries": 0}
    request.update(extra)
    with pytest.raises(ValueError):
        flight.queue.submit(**request, idempotency_key="sf-" + flight_id, _single_flight_id=flight_id)
    with flight.queue.connect(read_only=True) as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM compute_submission_keys").fetchone()[0] == 0
    monkeypatch.setattr(flight, "_ensure_source", ensure_source)
    admitted = submit(flight)
    assert admitted["status"] == "queued"
    assert flight.queue.get(admitted["source_job_id"])["priority"] == 50


def expire_flight(flight):
    with flight.queue.connect() as db:
        db.execute("UPDATE compute_single_flights SET expires_epoch=0")


def test_expired_pending_cannot_admit_after_restart(flight, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(flight, "_ensure_source", lambda _: None)
        pending = submit(flight)
    expire_flight(flight)
    restarted = SingleFlightQueue(JobQueue(flight.queue.db_path, flight.queue.policy))
    assert restarted.reconcile() == 1
    result = restarted.get(pending["consumer_id"], scope="owner-fixture")
    assert result["status"] == "failed"
    assert result["error"] == "SINGLE_FLIGHT_EXPIRED"
    with restarted.queue.connect() as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 0
        assert db.execute("SELECT request_json FROM compute_single_flights").fetchone()[0] is None


def test_expired_queued_source_is_not_claimable(flight):
    from app.job_queue import Provider

    result = submit(flight)
    expire_flight(flight)
    provider = Provider("fixture-local", "local", "fixture", 8192, 0, 1)
    assert flight.queue.claim("fixture-worker", [provider]) is None
    job = flight.queue.get(result["source_job_id"])
    assert job["status"] == "cancelled" and job["attempts"] == 0


def test_expiry_between_claim_and_dispatch_denies_wire_intent(flight):
    from app.job_queue import Provider

    result = submit(flight)
    provider = Provider("fixture-local", "local", "fixture", 8192, 0, 1)
    job = flight.queue.claim("fixture-worker", [provider])
    assert job["id"] == result["source_job_id"]
    expire_flight(flight)
    assert not flight.queue.record_local_request_dispatch(
        job["id"],
        provider.name,
        {"route": "/api/chat", "request_payload_sha256": "a" * 64},
        expected_attempt=job["attempts"],
    )
    with flight.queue.connect() as db:
        assert not db.execute(
            "SELECT 1 FROM compute_events WHERE job_id=? AND event_type='local_request_dispatched'", (job["id"],)
        ).fetchone()


def test_ordinary_submission_cannot_claim_single_flight_key(flight, monkeypatch):
    ensure_source = flight._ensure_source
    monkeypatch.setattr(flight, "_ensure_source", lambda _: None)
    pending = submit(flight)
    with flight.queue.connect(read_only=True) as db:
        flight_id = db.execute("SELECT id FROM compute_single_flights").fetchone()[0]
    with pytest.raises(ValueError, match="Single-flight submission keys are reserved"):
        flight.queue.submit(
            agent="a02", model="fixture", prompt="synthetic", max_retries=0, idempotency_key="sf-" + flight_id
        )
    with flight.queue.connect(read_only=True) as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM compute_submission_keys").fetchone()[0] == 0
    monkeypatch.setattr(flight, "_ensure_source", ensure_source)
    admitted = submit(flight)
    assert admitted["consumer_id"] == pending["consumer_id"]
    assert admitted["status"] == "queued"


def test_fresh_single_flight_cannot_dispatch_without_trusted_runtime_binding(flight):
    from app.job_queue import Provider

    result = submit(flight)
    second = submit(flight, "second")
    assert second["source_job_id"] == result["source_job_id"]
    provider = Provider("fixture-local", "local", "fixture", 8192, 0, 1)
    job = flight.queue.claim("fixture-worker", [provider])
    assert job["id"] == result["source_job_id"]
    assert job["attempts"] > 0
    assert flight.metrics()["eligible_duplicate_calls_avoided"] == 0
    with flight.queue.connect(read_only=True) as db:
        assert flight.queue._single_flight_source_fresh(db, job["id"])
    receipt = {"route": "/api/chat", "request_payload_sha256": "a" * 64}
    assert not flight.queue.record_local_request_dispatch(
        job["id"], provider.name, receipt, expected_attempt=job["attempts"]
    )
    with flight.queue.connect(read_only=True) as db:
        assert not db.execute(
            "SELECT 1 FROM compute_events WHERE job_id=? AND event_type='local_request_dispatched'",
            (job["id"],),
        ).fetchone()
    flight.queue.cancel(job["id"])
    ordinary = flight.queue.submit(agent="a02", model="fixture", prompt="ordinary fixture")
    claimed = flight.queue.claim("fixture-worker", [provider])
    assert claimed["id"] == ordinary["id"]
    assert flight.queue.record_local_request_dispatch(
        claimed["id"], provider.name, receipt, expected_attempt=claimed["attempts"]
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"request": {"agent": "a03", "model": "fixture", "prompt": "synthetic"}},
        {"request": {"agent": "a02", "model": "fixture", "prompt": "different"}},
        {"model_digest": "sha256:" + "b" * 64},
        {"prompt_version": "v2"},
        {"options": {"temperature": 1}},
        {"freshness_seconds": 120},
        {"work_key": "different-work"},
        {"independent": True},
    ],
)
def test_distinct_execution_contracts_never_share_source(flight, overrides):
    original = submit(flight)
    with pytest.raises(ValueError, match="Consumer identity conflicts"):
        submit(flight, **overrides)
    separate = submit(flight, "second", **overrides)
    assert separate["source_job_id"] != original["source_job_id"]
    assert separate["consumer_id"] != original["consumer_id"]
    assert submit(flight) == original
    assert submit(flight, "second", **overrides) == separate
    assert flight.metrics()["eligible_duplicate_calls_avoided"] == 0
    with flight.queue.connect(read_only=True) as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM compute_single_flights").fetchone()[0] == 2


def test_concurrent_equivalent_reservations_across_queue_instances(flight):
    instances = [
        SingleFlightQueue(JobQueue(flight.queue.db_path, flight.queue.policy))
        for _ in range(4)
    ]
    start = Barrier(len(instances), timeout=10)

    def reserve(index, instance):
        start.wait()
        return submit(instance, f"consumer-{index}")

    with ThreadPoolExecutor(max_workers=len(instances)) as pool:
        futures = [pool.submit(reserve, index, instance) for index, instance in enumerate(instances)]
        receipts = [future.result(timeout=30) for future in futures]
    assert len({receipt["consumer_id"] for receipt in receipts}) == len(instances)
    sources = {receipt["source_job_id"] for receipt in receipts}
    assert len(sources) == 1 and None not in sources
    assert all(receipt["status"] == "queued" and receipt["result"] is None for receipt in receipts)
    assert all(
        submit(instance, f"consumer-{index}") == receipts[index]
        for index, instance in enumerate(instances)
    )
    with flight.queue.connect(read_only=True) as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM compute_single_flights").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM compute_flight_consumers").fetchone()[0] == len(instances)
        assert db.execute(
            "SELECT count(*) FROM compute_events WHERE event_type='local_request_dispatched'"
        ).fetchone()[0] == 0
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert flight.metrics()["eligible_duplicate_calls_avoided"] == 0


def test_expected_contract_survives_atomic_admission_and_restart(flight):
    from app.single_flight import canonical

    result = submit(flight)
    with flight.queue.connect(read_only=True) as db:
        row = db.execute(
            "SELECT fingerprint,request_json,source_job_id,expected_contract_json FROM compute_single_flights"
        ).fetchone()
    assert row["request_json"] is None
    assert row["source_job_id"] == result["source_job_id"]
    contract = json.loads(row["expected_contract_json"])
    expected_request = {"agent": "a02", "model": "fixture", "prompt": "synthetic", "max_retries": 0}
    assert contract == {
        "schema": "orqevia.single-flight-expected.v1",
        "fingerprint": row["fingerprint"],
        "model_digest": "sha256:" + "a" * 64,
        "prompt_version_sha256": hashlib.sha256(b"v1").hexdigest(),
        "options_sha256": hashlib.sha256(canonical({"temperature": 0}).encode()).hexdigest(),
        "request_sha256": hashlib.sha256(canonical(expected_request).encode()).hexdigest(),
        "freshness_seconds": 60,
    }
    assert len(row["expected_contract_json"].encode()) < 1024
    restarted = SingleFlightQueue(JobQueue(flight.queue.db_path, flight.queue.policy))
    assert submit(restarted) == result
    assert submit(restarted, "second")["source_job_id"] == result["source_job_id"]
    assert restarted.metrics()["eligible_duplicate_calls_avoided"] == 0


def test_legacy_flight_is_not_upgraded_by_a_consumer_assertion(flight):
    original = submit(flight)
    # Simulate the prior schema and a historical reservation without a contract.
    with flight.queue.connect() as db:
        db.execute("ALTER TABLE compute_single_flights DROP COLUMN expected_contract_json")
    restarted = SingleFlightQueue(JobQueue(flight.queue.db_path, flight.queue.policy))
    assert submit(restarted) == original
    new = submit(restarted, "second")
    assert new["source_job_id"] != original["source_job_id"]
    with restarted.queue.connect(read_only=True) as db:
        rows = dict(db.execute("SELECT source_job_id,expected_contract_json FROM compute_single_flights"))
    assert rows[original["source_job_id"]] is None
    assert rows[new["source_job_id"]] is not None
    assert restarted.metrics()["eligible_duplicate_calls_avoided"] == 0


def test_freshness_option_cannot_shadow_execution_identity(flight):
    with pytest.raises(ValueError, match="Freshness is a separate"):
        submit(flight, options={"temperature": 0, "freshness_seconds": 999})
    assert flight.metrics()["accepted_consumers"] == 0


def test_matching_expected_contract_still_blocks_real_transport_path(flight, monkeypatch):
    import asyncio
    from types import SimpleNamespace
    from app import direct_stream
    from app.job_queue import Provider

    options = {"temperature": 0, "num_ctx": 128, "num_predict": 8}
    first = submit(flight, options=options)
    second = submit(flight, "second", options=options)
    provider = Provider("fixture-local", "local", "fixture", 8192, 0, 1)
    job = flight.queue.claim("fixture-worker", [provider])
    assert job["id"] == first["source_job_id"] == second["source_job_id"]
    settings = SimpleNamespace(
        ollama_base_url="http://fixture", keep_alive=0, context_tokens=128, max_output_tokens=8
    )
    payload, _, observed = direct_stream.inference_request(job, provider, settings=settings, options=lambda: options)
    with flight.queue.connect(read_only=True) as db:
        raw = db.execute(
            "SELECT expected_contract_json FROM compute_single_flights WHERE source_job_id=?", (job["id"],)
        ).fetchone()[0]
    expected = json.loads(raw)
    assert expected["options_sha256"] == observed["effective_options_sha256"]
    attempts = []

    def deny_network(*args, **kwargs):
        pytest.fail("Transport must not open without a trusted runtime binding")

    def dispatch(receipt):
        attempts.append(receipt)
        return flight.queue.record_local_request_dispatch(
            job["id"], provider.name, receipt, expected_attempt=job["attempts"]
        )

    monkeypatch.setattr(direct_stream.httpx, "AsyncClient", deny_network)
    with pytest.raises(PermissionError, match="Local dispatch evidence unavailable"):
        asyncio.run(direct_stream.infer(
            job, provider, settings=settings, capacity=lambda _: None, options=lambda: options,
            dispatch=dispatch, completion=lambda _: pytest.fail("No response was observed"),
        ))
    assert attempts == [{
        "route": "/api/chat",
        "request_payload_sha256": observed["request_payload_sha256"],
        "request_wire_sha256": hashlib.sha256(direct_stream._wire_body(payload)).hexdigest(),
    }]
    with flight.queue.connect(read_only=True) as db:
        assert not db.execute(
            "SELECT 1 FROM compute_events WHERE job_id=? AND event_type='local_request_dispatched'", (job["id"],)
        ).fetchone()
    assert flight.metrics()["eligible_duplicate_calls_avoided"] == 0
    assert all(flight.get(receipt["consumer_id"], scope="owner-fixture")["result"] is None
               for receipt in (first, second))


@pytest.mark.parametrize("error", [None, "fixture execution rejected"])
def test_single_flight_cannot_complete_without_authorized_dispatch(flight, error):
    from app.job_queue import Provider

    first = submit(flight)
    second = submit(flight, "second")
    provider = Provider("fixture-local", "local", "fixture", 8192, 0, 1)
    job = flight.queue.claim("fixture-worker", [provider])
    assert job["id"] == first["source_job_id"] == second["source_job_id"]
    assert not flight.queue.update_progress(job["id"], "unverified progress", expected_attempt=job["attempts"])
    assert not flight.queue.get(job["id"])["result"]
    # Simulate previously retained partial output to prove that failure cannot
    # preserve it through the ordinary streaming-output fallback.
    with flight.queue.connect() as db:
        db.execute("UPDATE compute_jobs SET result=? WHERE id=?", ("retained unverified output", job["id"]))
    rejected = flight.queue.finish(
        job["id"], result="unverified fixture output", expected_attempt=job["attempts"],
        error=error,
        inference_receipt={"request_payload_sha256": "a" * 64},
    )
    assert rejected["status"] == "failed"
    assert rejected["error"] == (error or "SINGLE_FLIGHT_RUNTIME_BINDING_REQUIRED")
    assert rejected["inference_receipt"] is None
    assert rejected["result"] is None
    assert flight.queue.get(job["id"])["result"] is None
    for receipt in (first, second):
        consumer = flight.get(receipt["consumer_id"], scope="owner-fixture")
        assert consumer["status"] == "failed" and consumer["result"] is None
    with flight.queue.connect(read_only=True) as db:
        assert not db.execute(
            "SELECT 1 FROM compute_events WHERE job_id=? AND event_type IN "
            "('local_request_dispatched','local_request_completed','completed')", (job["id"],)
        ).fetchone()
    assert flight.metrics()["eligible_duplicate_calls_avoided"] == 0

    ordinary = flight.queue.submit(agent="a02", model="fixture", prompt="ordinary fixture")
    claimed = flight.queue.claim("fixture-worker", [provider])
    assert claimed["id"] == ordinary["id"]
    assert flight.queue.update_progress(claimed["id"], "ordinary partial", expected_attempt=claimed["attempts"])
    assert flight.queue.get(claimed["id"])["result"] == "ordinary partial"
    assert flight.queue.finish(
        claimed["id"], result="ordinary fixture output", expected_attempt=claimed["attempts"]
    )["status"] == "completed"


@pytest.mark.parametrize("defect", [
    "prompt", "agent", "digest", "fingerprint", "schema", "legacy",
    "malformed_contract", "non_object_contract",
])
def test_pending_admission_rejects_contract_divergence(flight, monkeypatch, defect):
    from app.single_flight import canonical

    with monkeypatch.context() as patch:
        patch.setattr(flight, "_ensure_source", lambda _: None)
        consumer = submit(flight)
    with flight.queue.connect() as db:
        row = db.execute("SELECT id,request_json,expected_contract_json FROM compute_single_flights").fetchone()
        request = json.loads(row["request_json"])
        contract = json.loads(row["expected_contract_json"])
        if defect in ("prompt", "agent"):
            request[defect] = "changed prompt" if defect == "prompt" else "a03"
        elif defect == "digest":
            contract["request_sha256"] = "0" * 64
        elif defect == "fingerprint":
            contract["fingerprint"] = "0" * 64
        elif defect == "schema":
            contract["schema"] = "unknown"
        raw_contract = canonical(contract)
        if defect == "legacy":
            raw_contract = None
        elif defect == "malformed_contract":
            raw_contract = "{"
        elif defect == "non_object_contract":
            raw_contract = "[]"
        db.execute(
            "UPDATE compute_single_flights SET request_json=?,expected_contract_json=? WHERE id=?",
            (canonical(request), raw_contract, row["id"]),
        )
    with pytest.raises(ValueError, match="SINGLE_FLIGHT_REQUEST_CONTRACT_CONFLICT"):
        flight.queue.submit(**request, idempotency_key="sf-" + row["id"], _single_flight_id=row["id"])
    restarted = SingleFlightQueue(JobQueue(flight.queue.db_path, flight.queue.policy))
    assert restarted.reconcile() == 1
    result = restarted.get(consumer["consumer_id"], scope="owner-fixture")
    assert result["status"] == "failed" and result["source_job_id"] is None
    assert result["result"] is None and result["error"] == "REQUEST_REJECTED"
    with restarted.queue.connect(read_only=True) as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM compute_submission_keys").fetchone()[0] == 0
        assert tuple(db.execute("SELECT state,request_json FROM compute_single_flights").fetchone()) == ("FAILED", None)
    assert restarted.metrics()["eligible_duplicate_calls_avoided"] == 0


@pytest.mark.parametrize("raw", ["{", "[]", "null"])
def test_malformed_pending_payload_is_rejected_during_recovery(flight, monkeypatch, raw):
    with monkeypatch.context() as patch:
        patch.setattr(flight, "_ensure_source", lambda _: None)
        consumer = submit(flight)
    with flight.queue.connect() as db:
        db.execute("UPDATE compute_single_flights SET request_json=?", (raw,))
    restarted = SingleFlightQueue(JobQueue(flight.queue.db_path, flight.queue.policy))
    assert restarted.reconcile() == 1
    result = restarted.get(consumer["consumer_id"], scope="owner-fixture")
    assert result["status"] == "failed" and result["error"] == "REQUEST_REJECTED"
    assert result["source_job_id"] is None
    with restarted.queue.connect(read_only=True) as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 0
        assert db.execute("SELECT request_json FROM compute_single_flights").fetchone()[0] is None


def test_reordered_pending_json_preserves_admission_identity(flight, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(flight, "_ensure_source", lambda _: None)
        consumer = submit(flight)
    with flight.queue.connect() as db:
        request = json.loads(db.execute("SELECT request_json FROM compute_single_flights").fetchone()[0])
        db.execute("UPDATE compute_single_flights SET request_json=?",
                   (json.dumps(dict(reversed(list(request.items()))), indent=2),))
    restarted = SingleFlightQueue(JobQueue(flight.queue.db_path, flight.queue.policy))
    assert restarted.reconcile() == 1
    result = restarted.get(consumer["consumer_id"], scope="owner-fixture")
    assert result["status"] == "queued" and result["source_job_id"]
    assert submit(restarted) == result


@pytest.mark.parametrize("defect", ["unknown_field", "missing_agent", "null_agent", "invalid_priority"])
def test_corrupt_pending_shape_does_not_block_later_reservation(flight, monkeypatch, defect):
    with monkeypatch.context() as patch:
        patch.setattr(flight, "_ensure_source", lambda _: None)
        first = submit(flight)
        second = submit(flight, "second", work_key="next")
    with flight.queue.connect() as db:
        row = db.execute(
            "SELECT f.id,f.request_json FROM compute_single_flights f "
            "JOIN compute_flight_consumers c ON c.flight_id=f.id WHERE c.id=?",
            (first["consumer_id"],),
        ).fetchone()
        request = json.loads(row["request_json"])
        if defect == "unknown_field":
            request["unexpected"] = 1
        elif defect == "missing_agent":
            del request["agent"]
        elif defect == "null_agent":
            request["agent"] = None
        else:
            request["priority"] = []
        db.execute("UPDATE compute_single_flights SET request_json=?,created_epoch=0 WHERE id=?",
                   (json.dumps(request), row["id"]))
    restarted = SingleFlightQueue(JobQueue(flight.queue.db_path, flight.queue.policy))
    assert restarted.reconcile() == 2
    rejected = restarted.get(first["consumer_id"], scope="owner-fixture")
    admitted = restarted.get(second["consumer_id"], scope="owner-fixture")
    assert rejected["status"] == "failed" and rejected["error"] == "REQUEST_REJECTED"
    assert rejected["source_job_id"] is None and rejected["result"] is None
    assert admitted["status"] == "queued" and admitted["source_job_id"]
    with restarted.queue.connect(read_only=True) as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM compute_submission_keys").fetchone()[0] == 1
        assert db.execute("SELECT request_json FROM compute_single_flights WHERE id=?", (row["id"],)).fetchone()[0] is None
    assert restarted.metrics()["eligible_duplicate_calls_avoided"] == 0


@pytest.mark.parametrize("extra", [
    {"unexpected": 1}, {"self": None}, {"priority": []},
    {"model_role": None}, {"response_format": []}, {"ram_mb": None},
    {"vram_mb": []}, {"timeout_seconds": {}}, {"max_retries": False},
    {"ram_mb": 2**63}, {"max_cost_usd": []}, {"max_cost_usd": 10**400},
    {"classification": {}}, {"task_class": None}, {"preferred_provider": []},
    {"response_schema": []}, {"harness_envelope": []}, {"agent": None},
])
def test_invalid_caller_shape_never_reserves(flight, extra):
    request = {"agent": "a02", "model": "fixture", "prompt": "synthetic", **extra}
    with pytest.raises(ValueError):
        submit(flight, request=request)
    with flight.queue.connect(read_only=True) as db:
        assert db.execute("SELECT count(*) FROM compute_single_flights").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM compute_flight_consumers").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM compute_submission_keys").fetchone()[0] == 0


@pytest.mark.parametrize("extra", [
    {"unexpected": 1}, {"priority": []}, {"model_role": None}, {"ram_mb": 2**63},
])
def test_matching_digest_invalid_shape_is_contained_on_restart(flight, monkeypatch, extra):
    from app.single_flight import canonical

    with monkeypatch.context() as patch:
        patch.setattr(flight, "_ensure_source", lambda _: None)
        first = submit(flight)
        second = submit(flight, "second", work_key="next")
    with flight.queue.connect() as db:
        row = db.execute(
            "SELECT f.id,f.request_json,f.expected_contract_json FROM compute_single_flights f "
            "JOIN compute_flight_consumers c ON c.flight_id=f.id WHERE c.id=?",
            (first["consumer_id"],),
        ).fetchone()
        request = {**json.loads(row["request_json"]), **extra}
        raw = canonical(request)
        contract = json.loads(row["expected_contract_json"])
        contract["request_sha256"] = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        db.execute(
            "UPDATE compute_single_flights SET request_json=?,expected_contract_json=?,created_epoch=0 WHERE id=?",
            (raw, canonical(contract), row["id"]),
        )
    restarted = SingleFlightQueue(JobQueue(flight.queue.db_path, flight.queue.policy))
    assert restarted.reconcile() == 2
    rejected = restarted.get(first["consumer_id"], scope="owner-fixture")
    admitted = restarted.get(second["consumer_id"], scope="owner-fixture")
    assert rejected["status"] == "failed" and rejected["error"] == "REQUEST_REJECTED"
    assert rejected["source_job_id"] is None and rejected["result"] is None
    assert admitted["status"] == "queued" and admitted["source_job_id"]
    with restarted.queue.connect(read_only=True) as db:
        assert db.execute("SELECT count(*) FROM compute_jobs").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM compute_submission_keys").fetchone()[0] == 1
        assert db.execute("SELECT request_json FROM compute_single_flights WHERE id=?", (row["id"],)).fetchone()[0] is None
    assert restarted.metrics()["eligible_duplicate_calls_avoided"] == 0


@pytest.mark.parametrize("extra", [
    {}, {"priority": 50, "ram_mb": 1024, "max_cost_usd": 0},
    {"priority": "critical", "response_format": "strict_json", "response_schema": {"type": "object"}},
])
def test_supported_argument_shapes_preserve_reservation(flight, extra):
    request = {"agent": "a02", "model": "fixture", "prompt": "synthetic", **extra}
    result = submit(flight, request=request)
    assert result["status"] == "queued" and result["source_job_id"]
    assert submit(flight, request=request) == result
