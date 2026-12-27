"""Runtime adapter tests with real queue/store transactions and explicit fixture inference."""

from __future__ import annotations

import json
import threading

import pytest

from app.collective_intelligence import CollectiveConflict, CollectiveDenied, CollectivePrincipal
from app.job_queue import JobQueue, Provider, QueuePolicy, WorkerPool


@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_COLLECTIVE_ENABLED", "1")
    monkeypatch.setenv("ORQEVIA_PWA_OWNER_ACCOUNT_ID", "fixture-owner")
    monkeypatch.setenv("ORQEVIA_RUNTIME_REVISION", "9" * 40)
    monkeypatch.setenv("ORQEVIA_NODE_ID", "TEST")
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    from app import collective_runtime as rt
    from app import compute_queue_api, agent_notebook_api, collective_repair
    from app.agent_notebooks import AgentNotebookStore

    queue = JobQueue(tmp_path / "queue.db", QueuePolicy(global_concurrency=1))
    notebooks = AgentNotebookStore(tmp_path / "notebooks.db", embedder=lambda _: [1.0, 0.0])
    monkeypatch.setattr(compute_queue_api, "queue", queue)
    monkeypatch.setattr(agent_notebook_api, "_store", lambda: notebooks)
    monkeypatch.setattr(collective_repair, "get_notebook_store", lambda: notebooks)
    owner = rt._configured_principal("OWNER", "fixture-owner-session")
    return rt, queue, notebooks, owner


def complete(queue, result, *, agent="a01", prompt="Inspect actual fixture source"):
    job = queue.submit(agent=agent, prompt=prompt, max_retries=0, max_cost_usd=0, model_role="fast")
    provider = Provider("ollama-fast", "local", "fixture-model", 32768, 0, 1)
    queued = queue.claim("fixture-worker", [provider])
    assert queued["id"] == job["id"]
    return queue.finish(job["id"], result=result, inference_receipt={"model": "fixture-model"})


def test_routine_board_poll_avoids_full_replay_and_keeps_configured_owner_scope(runtime, monkeypatch):
    rt, _, _, owner = runtime
    store = rt.get_store()

    def expensive_replay(_):
        pytest.fail("Dashboard polling must not invoke the full audit replay")

    monkeypatch.setattr(store, "integrity", expensive_replay)
    for _ in range(2):
        status = rt.board_status(owner)
        assert status["metrics"]["registry_health"] == "NOT_CHECKED"
        assert status["metrics"]["integrity"]["pass"] is None
        assert status["metrics"]["agents"]["registered"] == 21
    other = CollectivePrincipal(owner.tenant_id, "other-owner", "other-session", roles=frozenset({"OWNER"}))
    with pytest.raises(CollectiveDenied):
        rt.board_status(other)


def test_completed_job_publication_actual_digest_private_notebook_idempotency(runtime):
    rt, queue, notebooks, owner = runtime
    job = complete(queue, "This source-bound fixture result remains a hypothesis.")
    published = rt.publish_job(job["id"], owner)
    assert published["state"] == "PUBLISHED" and published["classification"] == "HYPOTHESIS"
    assert published["notebook"]["state"] == "RECORDED"
    assert rt.publish_job(job["id"], owner)["claim_id"] == published["claim_id"]
    metric = rt.get_store().metrics(owner)
    assert metric["agents"]["verified_contributing_agents"] == 1
    assert metric["knowledge"]["verified_facts"] == 0
    evidence = rt.get_store().query(owner, "evidence", published["evidence_id"])
    assert evidence["data"]["content"]["model"] == "fixture-model"
    with notebooks.connect() as connection:
        row = connection.execute(
            "SELECT scope,source_ref FROM agent_memory_records WHERE memory_id=?", (published["notebook"]["memory_id"],)
        ).fetchone()
        assert row["scope"] == "private" and row["source_ref"] == "queue-job:" + job["id"]


def test_all_canonical_agents_publish_and_replay_without_duplicate_collective_records(runtime, monkeypatch, tmp_path):
    from contextlib import closing
    import hashlib

    from app import runtime as app_runtime
    from app.agent_registry import registered_agent_ids
    from app.event_fabric import EventFabric

    rt, queue, notebooks, owner = runtime
    events = EventFabric(str(tmp_path / "collective-events.db"))
    monkeypatch.setattr(app_runtime, "events", events)
    agents = sorted(registered_agent_ids(include_orchestrator=False))
    assert len(agents) == 21
    with closing(notebooks.connect()) as db:
        identity_rows = [tuple(row) for row in db.execute(
            "SELECT agent_id,source_ref,scope,section FROM agent_memory_records ORDER BY agent_id,source_ref"
        )]
    assert [(agent, scope, section) for agent, _, scope, section in identity_rows] == [
        (agent, "private", "identity") for agent in agents
    ]
    assert all(ref.startswith("registry:") for _, ref, _, _ in identity_rows)
    published = {}
    for agent in agents:
        finding = f"Synthetic source-bound contribution from {agent}; not a verified fact."
        job = complete(queue, finding, agent=agent)
        receipt = rt.publish_job(job["id"], owner)
        assert receipt["agent_id"] == agent
        assert receipt["state"] == "PUBLISHED" and receipt["classification"] == "HYPOTHESIS"
        assert receipt["qualification"] == "NOT_ESTABLISHED_BY_CONTRIBUTION"
        assert receipt["result_sha256"] == hashlib.sha256(finding.encode()).hexdigest()
        assert receipt["notebook"]["state"] == "RECORDED"
        assert receipt["event_projection"]["inserted"] and receipt["event_projection"]["projected"]
        published[agent] = receipt
    assert len({item["claim_id"] for item in published.values()}) == len(agents)
    assert len({item["evidence_id"] for item in published.values()}) == len(agents)
    for agent in reversed(agents):
        first = published[agent]
        replay = rt.publish_job(first["job_id"], owner)
        for key in ("agent_id", "claim_id", "evidence_id", "result_sha256", "notebook", "qualification"):
            assert replay[key] == first[key]
        assert not replay["event_projection"]["inserted"]
        assert all(item["replayed"] for item in replay["event_projection"]["projections"])
    store = rt.get_store()
    metrics = store.metrics(owner)
    assert metrics["agents"]["registered"] == len(agents)
    assert metrics["agents"]["verified_contributing_agents"] == len(agents)
    assert metrics["knowledge"]["claims"] == len(agents)
    assert metrics["knowledge"]["verified_facts"] == 0
    assert metrics["integrity"]["pass"]
    with closing(notebooks.connect()) as db:
        rows = db.execute(
            "SELECT agent_id,source_ref,scope,section FROM agent_memory_records ORDER BY agent_id,source_ref"
        ).fetchall()
        assert [tuple(row) for row in rows] == sorted(identity_rows + [
            (agent, "queue-job:" + published[agent]["job_id"], "private", "project_knowledge")
            for agent in agents
        ])
    with closing(events.connect()) as db:
        assert db.execute("SELECT count(*) FROM portfolio_events").fetchone()[0] == len(agents)
        assert db.execute("SELECT count(*) FROM event_projections WHERE status='projected'").fetchone()[0] == 4 * len(agents)
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_disabled_scope_incomplete_and_liveness_do_not_publish(runtime, monkeypatch):
    rt, queue, _, owner = runtime
    pending = queue.submit(agent="a01", prompt="Not executed")
    with pytest.raises(CollectiveConflict):
        rt.publish_job(pending["id"], owner)
    different = CollectivePrincipal("personal", "different-owner", "owner", roles=frozenset({"OWNER"}))
    with pytest.raises(CollectiveDenied):
        rt.publish_job(pending["id"], different)
    monkeypatch.setenv("ORQEVIA_COLLECTIVE_ENABLED", "0")
    with pytest.raises(CollectiveDenied):
        rt.get_store()


def test_model_question_real_output_gets_source_bound_investigation(runtime):
    rt, queue, _, owner = runtime
    requested = rt.start_investigation(owner, "a01", "agent:a01", "source-check-fixture")
    job = queue.claim("fixture-worker", [Provider("ollama-deep", "local", "fixture-model", 32768, 0, 1)])
    output = {
        "question": rt.QUESTION_FIELDS["source_sha256"],
        "field": "source_sha256",
        "reason": "Compare actual canonical bytes with the mirror",
        "gap_detected": False,
        "gap_description": "No pending source supplied",
    }
    queue.finish(job["id"], result=json.dumps(output), inference_receipt={"model": "fixture-model"})
    result = rt.publish_job(requested["job_id"], owner)
    assert result["investigation"]["outcome"] == "CONFIRMED"
    assert rt.get_store().metrics(owner)["challenges"]["resolved"] == 1
    assert rt.publish_job(requested["job_id"], owner)["investigation"]["state"] == "RESOLVED"


def test_unrelated_question_cannot_be_confirmed_by_a_field_comparison(runtime):
    rt, queue, _, owner = runtime
    requested = rt.start_investigation(owner, "a02", "agent:a02", "malicious-question-fixture")
    job = queue.claim("fixture-worker", [Provider("ollama-deep", "local", "fixture-model", 32768, 0, 1)])
    output = {
        "question": "Does this agent have unrestricted shell authority?",
        "field": "canonical_id",
        "reason": "Question does not match fixed source comparison",
    }
    queue.finish(job["id"], result=json.dumps(output))
    result = rt.publish_job(requested["job_id"], owner)
    assert result["investigation"]["state"] == "INCONCLUSIVE"
    assert rt.get_store().lookup_gap(owner, result["investigation"]["gap_id"])["state"] == "ASSIGNED"


def test_two_agents_observe_same_real_pending_gap_without_duplicate_findings(runtime):
    rt, queue, notebooks, owner = runtime
    from app.agent_notebooks import NotebookPrincipal

    notebooks.add_record(
        NotebookPrincipal("a09", "AGENT", "a09"),
        agent_id="a09",
        section="project_knowledge",
        content="Existing fixture source awaits its semantic index",
        source="fixture-existing-record",
        embed=False,
    )
    for agent in ("a01", "a02"):
        request = rt.start_investigation(owner, agent, "agent:" + agent, "real-gap-fixture-" + agent)
        job = queue.claim("fixture-worker", [Provider("ollama-deep", "local", "fixture-model", 32768, 0, 1)])
        output = {
            "question": rt.QUESTION_FIELDS["canonical_id"],
            "field": "canonical_id",
            "reason": "Validate actual registry identifier",
            "gap_detected": True,
            "gap_description": "Actual supplied private record is absent from semantic index",
        }
        queue.finish(job["id"], result=json.dumps(output))
        result = rt.publish_job(request["job_id"], owner)
        assert result["investigation"]["reported_gap_id"]
    assert rt.get_store().query(owner, "gaps")["total"] == 1
    assert rt.get_store().metrics(owner)["agents"]["gap_workflow_tested_agents"] == 2
    assert rt.get_store().integrity(owner)["pass"]


def test_queue_callback_failure_never_changes_completed_result(tmp_path):
    queue = JobQueue(tmp_path / "callback.db", QueuePolicy(global_concurrency=1))
    provider = Provider("fixture", "local", "fixture-model", 32768, 0, 1)
    called = threading.Event()

    def callback(job_id):
        assert queue.get(job_id)["status"] == "completed"
        called.set()
        raise RuntimeError("fixture registry unavailable")

    pool = WorkerPool(queue, [provider], lambda job, p: {"result": "Actual fixture output"}, on_complete=callback)
    job = queue.submit(agent="a01", prompt="Explicit synthetic inference fixture", max_retries=0)
    try:
        pool.start()
        assert called.wait(5)
    finally:
        pool.stop()
    assert queue.get(job["id"])["status"] == "completed"
    with queue.connect() as connection:
        row = connection.execute(
            "SELECT count(*) FROM compute_events WHERE job_id=? AND event_type='collective_publication_unavailable'",
            (job["id"],),
        ).fetchone()
        assert row[0] == 1


def test_reconciliation_checkpoint_reaches_old_completed_work_and_retries_failures(runtime, monkeypatch):
    rt, queue, _, owner = runtime
    # The old recent-50 scan never reached the first two completed jobs.
    ids = [complete(queue, f"Fixture finding {i}")["id"] for i in range(52)]
    ordered = sorted(ids)
    attempts = []
    failed_id = ordered[0]
    actual_publish = rt.publish_job

    def publish(job_id, principal):
        attempts.append(job_id)
        if job_id == failed_id:
            if attempts.count(job_id) == 1:
                raise OSError("synthetic publication outage")
            return actual_publish(job_id, principal)
        return {"state": "PUBLISHED", "notebook": {"state": "RECORDED"}}

    monkeypatch.setattr(rt, "publish_job", publish)
    monkeypatch.setattr(rt, "_probe_fabrics", lambda store: {"state": "FIXTURE"})
    monkeypatch.setattr(rt, "_bounded_notebook_repair", lambda store: {"state": "FIXTURE"})
    first = rt.reconcile_once(owner)
    assert first["scanned_completed_jobs"] == 50
    assert first["failures"] == 1 and first["state"] == "DEGRADED"
    assert first["checkpoint_advanced"] and not first["sweep_wrapped"]
    assert attempts == ordered[:50]

    # Recreate the store object to prove scan progress is durable, not a global cursor.
    from app.collective_intelligence import CollectiveStore
    store = CollectiveStore(rt.get_store().path)
    monkeypatch.setattr(rt, "get_store", lambda: store)
    second = rt.reconcile_once(owner)
    assert second["scanned_completed_jobs"] == 2 and second["sweep_wrapped"]
    assert attempts == ordered
    third = rt.reconcile_once(owner)
    assert third["scanned_completed_jobs"] == 50 and third["failures"] == 0
    assert attempts.count(failed_id) == 2
    assert queue.get(failed_id)["status"] == "completed"
    repeated = actual_publish(failed_id, owner)
    assert repeated["classification"] == "HYPOTHESIS"
    assert repeated["notebook"]["state"] == "RECORDED"
    assert store.metrics(owner)["knowledge"]["verified_facts"] == 0
    assert store.integrity(owner)["pass"]


def test_reconciliation_checkpoint_compare_and_swap_does_not_regress(runtime):
    rt, queue, _, owner = runtime
    store = rt.get_store()
    for i in range(51):
        complete(queue, f"Fixture {i}")
    scope, previous, ids = rt._completed_reconciliation_page(store, queue, owner)
    assert len(ids) == 50
    assert rt._advance_reconciliation_page(store, scope, previous, ids) == (True, False)
    assert rt._advance_reconciliation_page(store, scope, previous, ids) == (False, False)
    _, checkpoint, next_ids = rt._completed_reconciliation_page(store, queue, owner)
    assert checkpoint == ids[-1] and len(next_ids) == 1


@pytest.mark.parametrize("raw", [
    b'{"models":[],"models":[]}',
    b'{"models":[42]}',
    b'{"models":[{"name":"a","model":"b"}]}',
    b'{"models":[{"name":"a"},{"name":"a"}]}',
    b'{"models":[{"name":"a","digest":NaN}]}',
])
def test_collective_probe_rejects_ambiguous_model_observation(runtime, raw):
    rt, _, _, _ = runtime
    with pytest.raises(ValueError):
        rt._probe_receipt("tags", raw)


def test_collective_probe_uses_exact_wire_evidence_and_does_not_claim_inference(runtime):
    import hashlib

    rt, _, _, _ = runtime
    raw = b'{"models":[{"model":"fixture","digest":"abc"}]}'
    receipt = rt._probe_receipt("tags", raw)
    assert receipt["models"] == [{"name": "fixture", "digest": "abc"}]
    assert receipt["response_sha256"] == hashlib.sha256(raw).hexdigest()
    assert rt._probe_receipt("knowledge", b'{"index":null,"embedding_state":"LOADED"}') is None
    assert rt._probe_receipt("knowledge", b'{"index":{"status":"READY"},"embedding_state":"LOADED"}')
    assert rt._probe_receipt("geo", b'{"ok":1}') is None
    assert rt._probe_receipt("unknown", b'{"ok":true}') is None


def test_recurring_probe_does_not_observe_retired_external_provider(monkeypatch):
    from types import SimpleNamespace
    from app import collective_runtime as rt, compute_catalog, fabric_adapters, settings

    def forbidden():
        pytest.fail("retired catalog must not be read during periodic observation")

    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN", "")
    monkeypatch.setattr(settings, "SETTINGS", SimpleNamespace(ollama_base_url="http://invalid.example:11434"))
    monkeypatch.setattr(rt, "_configured_principal", lambda: CollectivePrincipal("test", "owner", "actor", roles=frozenset({"OWNER"})))
    monkeypatch.setattr(compute_catalog, "load_catalog", forbidden)
    monkeypatch.setattr(fabric_adapters, "event_observation", lambda: {"health_scope": "FIXTURE"})
    monkeypatch.setattr(fabric_adapters, "mlp_observation", lambda: {"health_scope": "FIXTURE"})
    monkeypatch.setattr(rt, "_execution", lambda *args, **kwargs: {"id": "fixture-evidence"})
    observed = []

    def command(store, principal, operation, payload, key):
        assert operation == "registry.observe"
        observed.append(payload["canonical_id"])

    monkeypatch.setattr(rt, "_command", command)
    result = rt._probe_fabrics(object())
    assert observed == ["portfolio-event-fabric", "mlp-fabric"]
    assert [item["id"] for item in result["items"]] == observed
    assert all(item["state"] == "OBSERVED" for item in result["items"])
