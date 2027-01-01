from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import geo_ingest
from app.event_detection import DetectionEngine
from app.geo_ingest import ObservationStore
from app.orqevia import intelligence_api as ia
from app.rag_grounding import DocumentStore


FEATURE = {
    "type": "Feature",
    "id": "us7000e2e",
    "properties": {
        "mag": 4.7,
        "place": "Near test location",
        "time": 1760000000000,
        "url": "https://earthquake.usgs.gov/eventpage/us7000e2e",
        "status": "reviewed",
    },
    "geometry": {"type": "Point", "coordinates": [103.8, 1.3, 10.0]},
}


def test_end_to_end_api_path(monkeypatch, tmp_path):
    monkeypatch.setattr(ia, "OBSERVATIONS", ObservationStore(tmp_path / "obs.db"))
    monkeypatch.setattr(ia, "DOCUMENTS", DocumentStore())
    monkeypatch.setattr(ia, "DETECTION", DetectionEngine(tmp_path / "alerts.json"))
    monkeypatch.setattr(geo_ingest, "_http_fetch", lambda url, timeout: {"features": [FEATURE]})
    api = FastAPI()
    api.include_router(ia.router)
    client = TestClient(api)

    ingest = client.post("/api/orqevia/intelligence/ingest/run")
    assert ingest.status_code == 200 and ingest.json()["inserted"] == 1

    events = client.get("/api/orqevia/intelligence/geo/events")
    assert events.status_code == 200 and events.json()["count"] == 1

    rag = client.post("/api/orqevia/intelligence/rag/retrieve", json={"query": "earthquake magnitude"})
    assert rag.status_code == 200 and rag.json()["status"] == "GROUNDED"
    assert rag.json()["results"][0]["content_is_authority"] is False


def test_predictive_baseline_discloses_mixed_observations_and_duplicate_time(monkeypatch, tmp_path):
    store = ObservationStore(tmp_path / "forecast.db")
    monkeypatch.setattr(ia, "OBSERVATIONS", store)
    try:
        base = {"kind": "earthquake", "ingested_at": "2026-12-19T00:00:00Z"}
        for i in range(6):
            store.upsert({**base, "event_id": f"e{i}", "observed_at": f"2026-12-{i+1:02}T00:00:00Z",
                          "magnitude": i}, {})
        store.upsert({"kind": "weather", "event_id": "w", "observed_at": "2026-12-19T00:00:00",
                      "ingested_at": base["ingested_at"]}, {})
        api = FastAPI()
        api.include_router(ia.router)
        with TestClient(api) as client:
            response = client.get("/api/orqevia/intelligence/predictive/baseline")
            assert response.status_code == 200
            result = response.json()
            assert result["observations_read"] == 7
            assert result["observation_limit"] == 500
            assert result["sample_may_be_truncated"] is False
            assert result["earthquake_observations"] == 6
            assert result["other_observations_excluded"] == 1
            assert result["justified"] and result["mae"] == 1

            store.upsert({**base, "event_id": "dupe", "observed_at": "2026-12-06T08:00:00+08:00",
                          "magnitude": 7}, {})
            before = store.query(limit=500)
            response = client.get("/api/orqevia/intelligence/predictive/baseline")
            assert response.status_code == 200
            result = response.json()
            assert not result["justified"]
            assert result["reason"] == "duplicate observation timestamp"
            assert result["earthquake_observations"] == 7
            assert result["mae"] is None and not result["predictions"]
            assert store.query(limit=500) == before
    finally:
        store._conn.close()


def test_predictive_baseline_marks_bounded_sample_when_limit_reached(monkeypatch):
    class BoundedStore:
        def query(self, *, limit):
            assert limit == 500
            return [{"kind": "weather"} for _ in range(limit)]

    monkeypatch.setattr(ia, "OBSERVATIONS", BoundedStore())
    api = FastAPI()
    api.include_router(ia.router)
    with TestClient(api) as client:
        response = client.get("/api/orqevia/intelligence/predictive/baseline")
    assert response.status_code == 200
    result = response.json()
    assert result["observation_limit"] == result["observations_read"] == 500
    assert result["sample_may_be_truncated"] is True
    assert result["other_observations_excluded"] == 500
    assert not result["justified"] and result["mae"] is None
