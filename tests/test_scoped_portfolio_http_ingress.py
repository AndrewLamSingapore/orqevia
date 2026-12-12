"""Exercise the optional public fixture credential through the existing HTTP route."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import cognitive_api
from app.event_fabric import EventFabric


def test_scoped_fixture_credential_and_owner_isolation(tmp_path, monkeypatch):
    fabric = EventFabric(str(tmp_path / "events.db"))
    monkeypatch.setattr(cognitive_api, "events", fabric)
    owner = "synthetic-owner-fixture-only"
    producer = "synthetic-producer-fixture-token-only-32"
    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN", owner)
    monkeypatch.setenv("ORQEVIA_PORTAL_FIXTURE_TOKEN", producer)
    app = FastAPI()
    app.include_router(cognitive_api.router)
    client = TestClient(app)
    path = "/api/cognitive/events"
    headers = {"Authorization": f"Bearer {producer}"}
    event_id = "portal-public-fixture:" + "a" * 32
    event = {
        "schema_version": "1.0.0",
        "event_id": event_id,
        "event_type": "portal.experiment.completed",
        "source": "the-portal",
        "occurred_at": "2026-12-12T00:00:00Z",
        "correlation_id": event_id,
        "subject_id": None,
        "evidence_level": "E1",
        "provenance": ["synthetic:portal-public-fixture"],
        "payload": {"synthetic": True},
    }

    for changes in (
        {"source": "velyqua"},
        {"event_type": "portal.experiment.other"},
        {"evidence_level": "E2"},
        {"subject_id": "other-subject"},
        {"event_id": "ordinary-event"},
        {"correlation_id": "other-correlation"},
        {"provenance": ["untrusted"]},
        {"payload": {"synthetic": True, "private": "fixture"}},
        {"payload": {"synthetic": 1}},
    ):
        assert client.post(path, json={**event, **changes}, headers=headers).status_code == 403
    assert fabric.recent() == []
    assert client.get(path, headers=headers).status_code == 401
    assert client.get("/api/cognitive/episodes", headers=headers).status_code == 401
    first = client.post(path, json=event, headers=headers)
    assert first.status_code == 200
    assert first.json()["projected"] is True
    assert first.json()["inserted"] is True
    replay = client.post(path, json=event, headers=headers)
    assert replay.json()["inserted"] is False
    assert len(fabric.memory.recent_episodes()) == 1

    monkeypatch.delenv("ORQEVIA_PORTAL_FIXTURE_TOKEN")
    assert client.post(path, json=event, headers=headers).status_code == 401
    assert client.post(path, json=event, headers={"Authorization": f"Bearer {owner}"}).status_code == 200
    monkeypatch.setenv("ORQEVIA_PORTAL_FIXTURE_TOKEN", owner)
    assert client.post(path, json=event, headers={"Authorization": f"Bearer {owner}"}).status_code == 503
    monkeypatch.setenv("ORQEVIA_PORTAL_FIXTURE_TOKEN", "short-fixture")
    assert client.post(path, json=event, headers={"Authorization": "Bearer short-fixture"}).status_code == 503

    monkeypatch.setenv("ORQEVIA_PORTAL_FIXTURE_TOKEN", producer)
    monkeypatch.delenv("ORQEVIA_SPINE_TOKEN")
    assert client.post(path, json=event, headers=headers).status_code == 503
    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN", owner)
    monkeypatch.setenv("ORQEVIA_PORTAL_FIXTURE_TOKEN", "non-ascii-\u00e9-token-" + "x" * 32)
    assert client.post(path, json=event, headers=headers).status_code == 503
    monkeypatch.setenv("ORQEVIA_PORTAL_FIXTURE_TOKEN", producer)
    assert client.post(path, json=event, headers=[(b"Authorization", b"Bearer \xe9")]).status_code == 401
    assert len(fabric.memory.recent_episodes()) == 1
