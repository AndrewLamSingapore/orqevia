"""Real numerical/event persistence tests; cloud rows are declared fixtures."""

import json

import pytest

from app import fabric_adapters as fa
from app.job_queue import JobQueue, Provider


@pytest.fixture
def local(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    from app import runtime, compute_queue_api
    from app.event_fabric import EventFabric

    events = EventFabric(str(tmp_path / "events.db"))
    queue = JobQueue(tmp_path / "jobs.db")
    monkeypatch.setattr(runtime, "events", events)
    monkeypatch.setattr(compute_queue_api, "queue", queue)
    return events, queue


def complete(queue):
    job = queue.submit(agent="a01", prompt="Explicit fixture output", max_retries=0)
    queue.claim("fixture", [Provider("ollama-fast", "local", "fixture", 32768, 0, 1)])
    return queue.finish(job["id"], result="An actual fixture execution, not a production claim.")


def test_event_projects_replays_reads_back_and_recovers_failure(local, monkeypatch, tmp_path):
    events, queue = local
    job = complete(queue)
    with pytest.raises(ValueError):
        fa.event_observation()
    first = fa.publish_event(job)
    assert first["inserted"] and first["projected"]
    second = fa.publish_event(job)
    assert not second["inserted"] and all(p["replayed"] for p in second["projections"])
    from tests.test_fabric_adapter_runtime_coverage import assert_receipt

    observation = assert_receipt(tmp_path, "f05", "verify_latest_projection", {})
    assert observation["projectors_verified"] == 4
    assert observation["job_id"] == job["id"]
    assert observation["auto_promoted"] is False
    with events.memory.connect() as db:
        assert db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] == 1
    with events.connect() as db:
        db.execute("UPDATE event_projections SET status='failed' WHERE projector='semantic_graph'")
    with pytest.raises(ValueError):
        fa.event_observation()
    assert fa.publish_event(job)["projected"]
    assert fa.event_observation()["persistence_integrity"] == "PASS"
    forged = {**job, "result": "Changed after completion"}
    with pytest.raises(ValueError):
        fa.publish_event(forged)


def test_v3_source_and_exact_historical_replay(local, monkeypatch):
    events, queue = local
    job = complete(queue)
    captured = []
    with monkeypatch.context() as patch:
        patch.setattr(events, "ingest", lambda event: captured.append(event))
        fa.publish_event(job)
    event = captured[0]
    assert event["source"] == "orqevia"
    historical = {**event, "source": "prime"}
    # Seed a declared v2 database fixture, not an admitted v3 legacy event.
    with events.connect() as db:
        db.execute(
            "INSERT INTO portfolio_events (event_id,schema_version,event_type,source,occurred_at,evidence_level,correlation_id,subject_id,provenance_json,payload_json,received_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (historical["event_id"], historical["schema_version"], historical["event_type"],
             historical["source"], historical["occurred_at"], historical["evidence_level"],
             historical["correlation_id"], historical["subject_id"],
             json.dumps(historical["provenance"], sort_keys=True),
             json.dumps(historical["payload"], sort_keys=True), historical["occurred_at"]),
        )
    with pytest.raises(ValueError):
        events.ingest(historical)
    assert fa.publish_event(job)["projected"]
    assert not fa.publish_event(job)["inserted"]
    assert fa.event_observation()["projectors_verified"] == 4
    with events.connect() as db:
        assert db.execute("SELECT source FROM portfolio_events").fetchone()[0] == "prime"
        assert db.execute("SELECT count(*) FROM portfolio_events").fetchone()[0] == 1
    with pytest.raises(ValueError):
        fa.publish_event({**job, "result": "different"})
    fresh = complete(queue)
    assert fa.publish_event(fresh)["inserted"]
    with events.connect() as db:
        assert db.execute("SELECT source FROM portfolio_events WHERE correlation_id=?", (fresh["id"],)).fetchone()[0] == "orqevia"


def test_event_rejects_forged_persisted_binding(local):
    events, queue = local
    fa.publish_event(complete(queue))
    with events.connect() as db:
        row = db.execute("SELECT event_id,payload_json FROM portfolio_events").fetchone()
        payload = json.loads(row["payload_json"])
        payload["result_sha256"] = "f" * 64
        db.execute(
            "UPDATE portfolio_events SET payload_json=? WHERE event_id=?", (json.dumps(payload), row["event_id"])
        )
    with pytest.raises(ValueError):
        fa.event_observation()


@pytest.mark.parametrize("target", ["memory", "graph", "evaluation"])
def test_event_detects_projector_content_tampering(local, target):
    events, queue = local
    fa.publish_event(complete(queue))
    assert fa.event_observation()["projectors_verified"] == 4
    if target == "memory":
        with events.memory.connect() as db:
            original = json.loads(db.execute("SELECT content_json FROM episodic_memory").fetchone()[0])
            original["payload"] = {"forged": "payload"}
            db.execute("UPDATE episodic_memory SET content_json=?", (json.dumps(original),))
    elif target == "graph":
        with events.connect() as db:
            db.execute("UPDATE semantic_graph_nodes SET attributes_json='{}'")
    else:
        with events.connect() as db:
            db.execute("UPDATE event_evaluations SET provenance_count=99")
    with pytest.raises(ValueError):
        fa.event_observation()


def test_reviewed_reference_actual_inference_reload_and_no_agent_authority(monkeypatch, tmp_path):
    monkeypatch.setattr(fa, "_MLP", None)
    first = fa.mlp_infer([{"x": 0.5}, {"x": 1.5}], "fixture-reference")
    assert first["output"][0] == pytest.approx(0.25, abs=0.3)
    assert first["output"][1] == pytest.approx(2.25, abs=0.6)
    assert first["grants_agent_authority"] is False and first["automatic_training"] is False
    from tests.test_fabric_adapter_runtime_coverage import assert_receipt

    observed = assert_receipt(tmp_path, "f06", "reference_infer", {"rows": [{"x": 0.5}, {"x": 1.5}]})
    assert observed["output"] == first["output"]
    assert observed["artifact_hash"] == first["artifact_hash"]
    assert observed["grants_agent_authority"] is False and observed["automatic_training"] is False
    fabric = fa.get_mlp()
    model = next(iter(fabric.models.values()))
    with pytest.raises(PermissionError):
        fabric.infer_for_agent(
            "a12",
            model["model_id"],
            [{"x": 0.5}],
            trace_id="fixture-agent",
            certification={},
            capability_decision={},
            runtime_healthy=True,
        )
    monkeypatch.setattr(fa, "_MLP", None)
    assert fa.mlp_infer([{"x": 0.5}, {"x": 1.5}], "fixture-reload")["output"] == first["output"]
    assert fa.mlp_observation()["qualification"] == "NO_DOMAIN_OR_AGENT_CERTIFICATION"


@pytest.mark.parametrize(
    "rows", [[{"x": True}], [{"x": float("nan")}], [{"x": 3.0}], [{"z": 1.0}], [], [{"x": 0.5}] * 33]
)
def test_reference_rejects_bad_inputs(rows):
    with pytest.raises(ValueError):
        fa.mlp_infer(rows, "fixture-invalid")


def test_unreviewed_or_tampered_artifact_cannot_register(tmp_path, monkeypatch):
    fa.get_mlp()
    content = fa.REFERENCE_PATH.read_bytes()
    forged = tmp_path / "forged.json"
    forged.write_bytes(content + b" ")
    monkeypatch.setattr(fa, "REFERENCE_PATH", forged)
    with pytest.raises(ValueError):
        fa.get_mlp()


def test_hf_accounting_observer_is_retired_without_rewriting_historical_evidence(local, tmp_path):
    _, queue = local
    job = complete(queue)
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET provider='hf-fixture',model='fixture-model',"
                   "allow_cloud=1,data_classification='CLOUD_PERMITTED',max_cost_usd=.01,"
                   "actual_cost_usd=.00001 WHERE id=?", (job['id'],))
    from app.outcome_metrics import OutcomeMetrics
    ledger = OutcomeMetrics(tmp_path / 'compute-ledger.db')
    ledger.record(attempt_id='historical-fixture', task_id=job['id'], task_class='classification',
        tier='FAST', seconds=.1, input_tokens=0, output_tokens=0, agent_id='a01',
        provider='hf-fixture', model='fixture-model',success=True)
    with ledger.connect() as db:
        db.execute("UPDATE reasoning_attempts SET cost=.00001")
        original = db.execute("SELECT * FROM reasoning_attempts").fetchall()
    before = queue.get(job['id'])
    with pytest.raises(ValueError, match='EXTERNAL_PROVIDER_EXECUTION_RETIRED'):
        fa.hf_observation({'enabled': True, 'id':'hf-fixture','model':'fixture-model'})
    assert queue.get(job['id']) == before
    with ledger.connect() as db:
        assert db.execute("SELECT * FROM reasoning_attempts").fetchall() == original
