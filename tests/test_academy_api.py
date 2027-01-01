"""Isolated HTTPS-origin API contracts; no live model execution claimed."""

from unittest.mock import patch
from dataclasses import replace
import pytest

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import academy_api
from app.agent_coaching import CoachingController
from app.job_queue import JobQueue


def fixture(tmp_path, monkeypatch, model='gemma3:12b'):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_OPEN_ACCESS", "1")
    monkeypatch.setenv("ORQEVIA_RUNTIME_REVISION", "a" * 40)
    monkeypatch.setattr(academy_api,'SETTINGS',replace(academy_api.SETTINGS,deep_model=model))
    queue = JobQueue(tmp_path / "queue.db")
    controller = CoachingController(tmp_path / "agent-coaching.db", queue, source_revision="a" * 40, model=model)
    app = FastAPI()
    app.include_router(academy_api.router)
    return TestClient(app, base_url="https://testserver"), queue, controller


def test_catalog_paths_auth_and_no_answers(tmp_path, monkeypatch):
    client, queue, controller = fixture(tmp_path, monkeypatch)
    value = client.get("/api/academy/probability").json()
    assert len(value["lessons"]) == 14 and len(value["agents"]) == 21
    assert value["certification_awarded"] is False
    for agent in value["agents"]:
        record = client.get("/api/academy/agents/" + agent).json()
        assert len(record["topic_ids"]) == 14 and record["retained_methods"] == []
    assert client.get("/api/academy/agents/not-an-agent").status_code == 404
    monkeypatch.setenv("ORQEVIA_OPEN_ACCESS", "0")
    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN", "fixture-authority-not-a-real-secret")
    assert client.get("/api/academy/probability").status_code == 401


def test_notification_dispatches_existing_owned_job_only(tmp_path, monkeypatch):
    client, queue, controller = fixture(tmp_path, monkeypatch)
    controller.ensure_cohort()
    controller.tick()
    job = queue.list()[0]
    with patch("app.compute_queue_api.queue", queue), patch("app.compute_queue_api.dispatch") as dispatch:
        response = client.post("/api/academy/notify/" + job["id"])
        assert response.status_code == 200
        dispatch.assert_called_once_with(job["id"])
        assert len(queue.list()) == 1
        monkeypatch.setenv("ORQEVIA_RUNTIME_REVISION", "b" * 40)
        assert client.post("/api/academy/notify/" + job["id"]).status_code == 409
        assert dispatch.call_count == 1
        monkeypatch.setenv("ORQEVIA_RUNTIME_REVISION", "a" * 40)
        with queue.connect() as db:
            db.execute("UPDATE compute_jobs SET prompt='changed'")
        assert client.post("/api/academy/notify/" + job["id"]).status_code == 409
        assert dispatch.call_count == 1


@pytest.mark.parametrize('model',['gemma3:1b','qualified-alternative:local'])
def test_notification_binds_configured_model_without_exclusive_name(tmp_path,monkeypatch,model):
    client,queue,controller=fixture(tmp_path,monkeypatch,model)
    controller.ensure_cohort();controller.tick()
    job=queue.list()[0]
    with patch('app.compute_queue_api.queue',queue),patch('app.compute_queue_api.dispatch') as dispatch:
        assert client.post('/api/academy/notify/'+job['id']).status_code==200
        dispatch.assert_called_once_with(job['id'])
        with queue.connect() as db:db.execute("UPDATE compute_jobs SET model='unbound-model' WHERE id=?",(job['id'],))
        assert client.post('/api/academy/notify/'+job['id']).status_code==409
        assert dispatch.call_count==1


def test_retention_rejects_unproven_or_modified_methods(tmp_path, monkeypatch):
    client, queue, controller = fixture(tmp_path, monkeypatch)
    controller.ensure_cohort("probability-foundations")
    from app.probability_curriculum import LESSONS, VERSION

    with controller.connect() as db:
        session = dict(db.execute("SELECT * FROM coaching_sessions LIMIT 1").fetchone())
        session.update(phase="acceptance", job_id="fixture-assessment")
        event = controller.event(db, session, "FAIL")
        topic, _, method = LESSONS[0]
        db.execute(
            "INSERT INTO academy_retained_methods VALUES(?,?,?,?,?,?,?,?)",
            (session["agent"], topic, VERSION, method, event, "fixture-assessment", "a" * 40, 1),
        )
    assert academy_api.retained_methods(session["agent"]) == []
    with controller.connect() as db:
        db.execute("UPDATE coaching_events SET outcome='PASS'")
    assert academy_api.retained_methods(session["agent"]) == []
    with controller.connect() as db:
        db.execute("UPDATE academy_retained_methods SET method='untrusted model text'")
    assert academy_api.retained_methods(session["agent"]) == []


def test_current_qualified_methods_are_relevant_and_historical_records_survive(tmp_path, monkeypatch):
    import json
    from app.probability_curriculum import exercise, LESSONS
    from app.agent_conditioning import append_retained_learning
    from app import agent_dispatch_api
    from app.agent_dispatch_api import AgentRequest
    from app.agent_conditioning import install_direct_dispatch_conditioning
    client, queue, controller = fixture(tmp_path, monkeypatch)
    controller.ensure_cohort("probability-foundations")
    with controller.connect() as db:
        db.execute("UPDATE coaching_sessions SET state='DONE' WHERE agent!='a06'")
    for phase in ("baseline", "practice", "acceptance"):
        assert controller.tick() == "SUBMITTED"
        with controller.connect() as db:
            row = db.execute("SELECT * FROM coaching_sessions WHERE agent='a06'").fetchone()
        result = json.dumps({"calculation": "Controlled fixture, no model claim.",
                             "results": exercise("a06", row["seed"], phase)[1]})
        with queue.connect() as db:
            db.execute("UPDATE compute_jobs SET status='completed',result=?,started_at='2026-01-01T00:00:00Z',completed_at='2026-01-01T00:01:00Z' WHERE status='queued'", (result,))
        assert controller.tick() == "PASS"
    methods = client.get("/api/academy/agents/a06").json()["retained_methods"]
    assert len(methods) == len(LESSONS)
    assert all(x["grants_execution_authority"] is False for x in methods)
    assert append_retained_learning("base", "a06", "Check inventory variance") == "base"
    prompt = append_retained_learning("base", "a06", "Calculate conditional probability")
    assert "conditional:" in prompt and "bayes:" not in prompt
    assert "assessment "+methods[0]["assessment_event_id"] in prompt
    from app.agent_dispatch_api import Tier
    install_direct_dispatch_conditioning()
    with patch("app.agent_conditioning.condition_prompt", side_effect=lambda prompt, _: prompt):
        base = AgentRequest(capability="responsibility.a06", objective="Calculate conditional probability")
        assert "conditional:" in agent_dispatch_api.packed_inference_prompt(base, Tier.MINI, "a06", "fixture")
        for override in ({"response_format": "strict_json"}, {"data_classification": "SENSITIVE"},
                         {"classification": "R1"}, {"max_cost_usd": 1},
                         {"deterministic_operation": "sha256"},
                         {"objective": "Summarize inventory", "context": "conditional probability"}):
            request = base.model_copy(update=override)
            assert "Retained Academy methods" not in agent_dispatch_api.packed_inference_prompt(request, Tier.MINI, "a06", "fixture")
    monkeypatch.setenv("ORQEVIA_RUNTIME_REVISION", "b"*40)
    assert academy_api.retained_methods("a06") == []
    monkeypatch.setenv("ORQEVIA_RUNTIME_REVISION", "a"*40)
    with controller.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM academy_retained_methods").fetchone()[0] == len(LESSONS)
        db.execute("UPDATE coaching_programs SET program_id='role'")
    assert academy_api.retained_methods("a06") == []
    with controller.connect() as db:
        db.execute("UPDATE coaching_programs SET program_id='probability-foundations'")
        db.execute("UPDATE academy_retained_methods SET method='untrusted model text' WHERE topic_id='conditional'")
    assert len(academy_api.retained_methods("a06")) == len(LESSONS)-1
    with controller.connect() as db:
        db.execute("UPDATE coaching_events SET details_json='{}' WHERE phase='acceptance' AND outcome='PASS'")
    assert academy_api.retained_methods("a06") == []
