"""Qualification of the offline wrapper through the real owner-authenticated API."""
from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app import forecast_workflow, operational_workflows
from app.action_records import close_ledgers
from app.artifact_factory import ArtifactFactory
from research.product_cellular_workflows import Episode, canonical
from research.product_cellular_workflow_benchmark import (
    api, forecast_fixture, HEADERS, ROUTE, TOKEN, stable_artifacts,
)


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN", TOKEN)
    monkeypatch.setenv("ORQEVIA_OPEN_ACCESS", "0")
    yield tmp_path
    assert close_ledgers()


def tabular():
    return {"objective": "Reconcile tabular totals", "rows": [
        {"item": "alpha", "amount": "0.10"}, {"item": "beta", "amount": "0.20"}
    ], "expected_total": "0.30"}


def submit(client, request):
    response = client.post(ROUTE, json=request, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def test_replay_and_expected_change_reuse_only_pure_cells(root):
    episode = Episode("tabular-reconciliation.v1", adaptive=True)
    with TestClient(api()) as client, patch.object(operational_workflows, "execute", episode):
        one = submit(client, tabular())
        assert one["validation"] == "PASS"
        assert all(row["executed"] for row in episode.last.values())
        two = submit(client, {**tabular(), "expected_total": "0.31"})
        assert two["validation"] == "FAIL"
        assert all(episode.last[key]["hit"] for key in episode.cells)
        assert episode.last["deliver"]["executed"]
    seen = set()
    reports = [stable_artifacts(x, root, seen)[0]["report"] for x in (one, two)]
    assert reports[0]["expected_total_matches"] is True
    assert reports[1]["expected_total_matches"] is False
    assert len(seen) == 2


def test_relevant_dependency_projection(root):
    episode = Episode("tabular-reconciliation.v1", adaptive=True)
    with TestClient(api()) as client, patch.object(operational_workflows, "execute", episode):
        submit(client, tabular())
        changed = tabular()
        changed["rows"][0]["amount"] = "0.11"
        result = submit(client, changed)
        assert not episode.last["normalize"]["hit"] and not episode.last["total"]["hit"]
        assert episode.last["quality"]["hit"] and result["validation"] == "FAIL"
        changed["rows"][0]["item"] = "beta"
        result = submit(client, changed)
        assert episode.last["total"]["hit"] and not episode.last["quality"]["hit"]
        assert result["tasks"]["quality"]["result"]["duplicate_item_rows"] == [1]


def test_types_and_equivalent_invalid_rows(root):
    episode = Episode("tabular-reconciliation.v1", adaptive=True)
    with TestClient(api()) as client, patch.object(operational_workflows, "execute", episode):
        changed = tabular()
        changed["rows"][0]["amount"] = 1
        submit(client, changed)
        changed["rows"][0]["amount"] = True
        out = submit(client, changed)
        assert not episode.last["normalize"]["hit"]
        assert out["tasks"]["quality"]["result"]["invalid_rows"] == [{"row": 0, "code": "INVALID_AMOUNT"}]
        changed["rows"][0]["amount"] = "invalid"
        submit(client, changed)
        assert not episode.last["normalize"]["hit"]
        assert episode.last["total"]["hit"] and episode.last["quality"]["hit"]
        assert canonical({"amount": True}) != canonical({"amount": 1})


def test_owner_denial_then_fresh_episode_no_cross_series_reuse(root):
    episode = Episode("tabular-reconciliation.v1", adaptive=True)
    with TestClient(api()) as client, patch.object(operational_workflows, "execute", episode):
        submit(client, tabular())
        assert client.post(ROUTE, json=tabular()).status_code == 401
        assert client.post(ROUTE, headers={"Authorization": "Bearer wrong"}, json=tabular()).status_code == 401
        assert episode.revisions == 1
        assert len(list((root / "artifacts").iterdir())) == 1
    episode.clear()
    assert episode.retained_bytes == 0
    with TestClient(api()) as client, patch.object(operational_workflows, "execute", episode):
        submit(client, tabular())
        assert all(row["executed"] for row in episode.last.values())


def test_corrupted_reused_result_rejected_then_recomputed(root):
    episode = Episode("tabular-reconciliation.v1", adaptive=True)
    with TestClient(api()) as client, patch.object(operational_workflows, "execute", episode):
        submit(client, tabular())
        key, _ = episode._previous["total"]
        episode._previous["total"] = (key, json.dumps("999").encode())
        result = submit(client, tabular())
        assert episode.last["total"]["hit"] and episode.last["deliver"]["executed"]
        assert result["status"] == "COMPLETED_WITH_FAILURES"
        assert result["artifacts"] == [] and episode.retained_bytes == 0
        assert submit(client, tabular())["validation"] == "PASS"
        assert all(row["executed"] for row in episode.last.values())


def test_readback_failure_is_not_cached_delivery(root):
    episode = Episode("tabular-reconciliation.v1", adaptive=True)
    with TestClient(api()) as client, patch.object(operational_workflows, "execute", episode):
        submit(client, tabular())
        with patch.object(ArtifactFactory, "retrieve", side_effect=FileNotFoundError) as failed:
            result = submit(client, tabular())
            assert failed.call_count == 2
        assert result["status"] == "COMPLETED_WITH_FAILURES" and not result["artifacts"]
        assert result["metrics"]["artifact_creations"] == 1
        assert episode.retained_bytes == 0
        assert submit(client, tabular())["validation"] == "PASS"
        assert all(row["executed"] for row in episode.last.values())


def test_historical_forecast_still_fails_qualification_and_reads_fresh(root):
    episode = Episode(forecast_workflow.TEMPLATE, adaptive=True)
    request = forecast_fixture()
    with TestClient(api()) as client, patch.object(forecast_workflow, "execute", episode), \
         patch.object(forecast_workflow, "fetch_world_unemployment", side_effect=AssertionError) as live:
        a = submit(client, request)
        changed = deepcopy(request)
        changed["snapshot"]["source_url"] += "/new-metadata"
        b = submit(client, changed)
        assert episode.last["predict"]["hit"]
        for name in ("research", "validate_history", "verify", "deliver"):
            assert episode.last[name]["executed"]
        assert a["validation"] == b["validation"] == "FAIL"
        assert b["authority_engine_attestation"] == "NOT_ESTABLISHED"
        assert not live.called
    seen = set()
    reports = [stable_artifacts(x, root, seen)[0]["report"] for x in (a, b)]
    assert reports[0]["forecast"] == reports[1]["forecast"]
    assert reports[0]["history"]["snapshot_sha256"] != reports[1]["history"]["snapshot_sha256"]
    assert not reports[1]["accepted_operational_outcome"]


def test_invalid_forecast_history_blocks_delivery_and_clears_revision(root):
    episode = Episode(forecast_workflow.TEMPLATE, adaptive=True)
    request = forecast_fixture()
    with TestClient(api()) as client, patch.object(forecast_workflow, "execute", episode):
        submit(client, request)
        broken = deepcopy(request)
        broken["snapshot"]["rows"][-1]["year"] = 1991
        failed = submit(client, broken)
        assert failed["status"] == "COMPLETED_WITH_FAILURES"
        assert failed["tasks"]["predict"]["status"] == "BLOCKED"
        assert failed["artifacts"] == [] and episode.retained_bytes == 0
        submit(client, request)
        assert all(row["executed"] for row in episode.last.values())


def test_episode_rejects_unknown_graph_and_live_source():
    episode = Episode(forecast_workflow.TEMPLATE, adaptive=True)
    with pytest.raises(ValueError, match="exact canonical graph"):
        episode((), {}, {})
    with pytest.raises(ValueError, match="supplied historical"):
        episode(episode.graph, {t.operation: lambda *args: None for t in episode.graph},
                {"request": {"source_mode": "world_bank"}})


@pytest.mark.parametrize("template,request_factory", [
    ("tabular-reconciliation.v1", tabular),
    ("row-validation.v1", lambda: {**tabular(), "objective": "Validate inconsistent rows",
                                   "rows": [{"item": "same", "amount": True}]}),
    (forecast_workflow.TEMPLATE, forecast_fixture),
])
def test_research_baseline_matches_unwrapped_product(root, template, request_factory):
    from research.product_cellular_workflow_benchmark import observation

    module = forecast_workflow if template == forecast_workflow.TEMPLATE else operational_workflows
    body = request_factory()
    with TestClient(api()) as client:
        original = submit(client, body)
        measured = Episode(template, adaptive=False)
        with patch.object(module, "execute", measured):
            fresh = submit(client, body)
        adaptive = Episode(template, adaptive=True)
        with patch.object(module, "execute", adaptive):
            submit(client, body)
            warm = submit(client, body)
        seen = set()
        normalized = [observation(result, stable_artifacts(result, root, seen))
                      for result in (original, fresh, warm)]
        assert normalized[0] == normalized[1] == normalized[2]
