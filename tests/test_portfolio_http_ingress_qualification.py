"""Qualify the existing owner-authenticated cognitive event HTTP boundary."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import cognitive_api
from app.event_fabric import EventFabric


def test_existing_http_ingress_receipts_and_recovery(tmp_path, monkeypatch):
    fabric = EventFabric(str(tmp_path / "events.db"))
    monkeypatch.setattr(cognitive_api, "events", fabric)
    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN", "synthetic-owner-fixture-only")
    app = FastAPI()
    app.include_router(cognitive_api.router)
    client = TestClient(app)
    path = "/api/cognitive/events"
    headers = {"Authorization": "Bearer synthetic-owner-fixture-only"}
    event = {
        "schema_version": "1.0.0",
        "event_id": "http-ingress-fixture",
        "event_type": "portal.experiment.completed",
        "source": "the-portal",
        "occurred_at": "2026-12-12T00:00:00Z",
        "correlation_id": "synthetic-http-fixture",
        "subject_id": "synthetic-http-subject",
        "evidence_level": "E1",
        "provenance": ["synthetic:http-fixture"],
        "payload": {"synthetic": True},
    }

    assert client.post(path, json=event).status_code == 401
    assert client.post(path, json=event, headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.post(path, json={**event, "source": "sky-tablet"}, headers=headers).status_code == 422
    assert fabric.recent() == []

    original = fabric._memory

    def interrupted(value):
        original(value)
        raise RuntimeError("synthetic interruption after memory commit")

    monkeypatch.setattr(fabric, "_memory", interrupted)
    first = client.post(path, json=event, headers=headers)
    assert first.status_code == 200
    assert first.json()["accepted"] is True
    assert first.json()["projected"] is False
    assert first.json()["event_id"] == event["event_id"]

    monkeypatch.setattr(fabric, "_memory", original)
    second = client.post(path, json=event, headers=headers)
    assert second.status_code == 200
    assert second.json()["accepted"] is True
    assert second.json()["projected"] is True
    assert second.json()["inserted"] is False
    assert second.json()["event_id"] == event["event_id"]
    assert len(fabric.memory.recent_episodes()) == 1

    conflict = {**event, "payload": {"synthetic": True, "changed": True}}
    assert client.post(path, json=conflict, headers=headers).status_code == 422
    assert fabric.recent()[0]["payload"] == event["payload"]

    monkeypatch.delenv("ORQEVIA_SPINE_TOKEN")
    assert client.post(path, json=event, headers=headers).status_code == 503
