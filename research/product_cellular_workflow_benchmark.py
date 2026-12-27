"""Run genuine owner-authenticated local workflows with disposable artifact stores.

Run from repository root: python -m research.product_cellular_workflow_benchmark OUTPUT.json
No live source retrieval, inference, credentials, deployment or production writes.
"""
from copy import deepcopy
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import platform
import runpy
import statistics
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import forecast_workflow, operational_workflows
from app.action_records import action_ledger, close_ledgers
from app.artifact_factory import ArtifactFactory
from research.product_cellular_workflows import Episode, GATES, canonical

ROOT = Path(__file__).resolve().parents[1]
TOKEN = "cellular-research-owner-fixture"
HEADERS = {"Authorization": "Bearer " + TOKEN}
ROUTE = "/api/workflows/objectives"
REPEATS = 5
SOURCE_FILES = ("app/workflow_engine.py", "app/operational_workflows.py",
                "app/forecast_workflow.py", "app/predictive_intelligence.py",
                "app/client_auth.py", "app/action_records.py", "app/artifact_factory.py",
                "tests/test_forecast_workflow.py", "tests/test_operational_workflows.py")


def forecast_fixture():
    return runpy.run_path(str(ROOT / "tests/test_forecast_workflow.py"))["request"]()


def families():
    # Actual producer and verification logic, controlled edit sequences rather
    # than observed customer revision frequencies. Includes low-reuse controls.
    table = runpy.run_path(str(ROOT / "tests/test_operational_workflows.py"))
    assert "OperationalWorkflowTests" in table
    for size in (2, 1000):
        rows = ([{"item": "alpha", "amount": "0.10"}, {"item": "beta", "amount": "0.20"}]
                if size == 2 else [{"item": f"row-{i}", "amount": "0.10"} for i in range(size)])
        base = {"objective": "Reconcile tabular totals", "rows": rows,
                "expected_total": "0.30" if size == 2 else "100.00"}
        changed = deepcopy(base)
        changed["rows"][0]["amount"] = "0.11"
        wrong = {**base, "expected_total": "0"}
        renamed = deepcopy(changed)
        renamed["rows"][-1]["item"] = "renamed"
        invalid = deepcopy(renamed)
        invalid["rows"][0]["amount"] = True
        invalid_other = deepcopy(invalid)
        invalid_other["rows"][0]["amount"] = "not-a-number"
        yield f"reconcile-{size}-mixed", "tabular-reconciliation.v1", [
            ("cold", base), ("replay", base), ("expected-only", wrong),
            ("amount-change", changed), ("name-change", renamed), ("invalid", invalid),
            ("equivalent-invalid", invalid_other), ("replay", invalid_other), ("restore", base),
            ("replay", base),
        ]
    base = {"objective": "Validate inconsistent rows", "rows": [
        {"item": "alpha", "amount": "1.00"}, {"item": "alpha", "amount": "2.00"},
        {"item": "wrong", "amount": True}, {"unexpected": "column"},
    ]}
    changes = []
    for i in range(10):
        updated = deepcopy(base)
        updated["rows"][0]["amount"] = f"{i + 1}.00"
        updated["rows"][1]["item"] = f"changed-{i}"
        changes.append(("cold" if i == 0 else "all-relevant-change", updated))
    yield "row-validation-changed-heavy", "row-validation.v1", changes

    base = forecast_fixture()
    provenance = deepcopy(base)
    provenance["snapshot"]["source_url"] += "/revised-metadata"
    reversed_rows = deepcopy(provenance)
    reversed_rows["snapshot"]["rows"].reverse()
    revised = deepcopy(reversed_rows)
    revised["snapshot"]["rows"][0]["value"] = 4.8
    horizon = {**revised, "target_year": 2028, "objective": "Forecast world unemployment in 2028"}
    broken = deepcopy(horizon)
    broken["snapshot"]["rows"][0]["year"] = 1991
    yield "forecast-historical-snapshot", forecast_workflow.TEMPLATE, [
        ("cold", base), ("replay", base), ("source-metadata", provenance),
        ("row-order", reversed_rows), ("history-revision", revised), ("replay", revised),
        ("target-change", horizon), ("invalid-history", broken), ("restore", horizon),
        ("replay", horizon),
    ]


def digest(value):
    return sha256(canonical(value)).hexdigest()


def stable_artifacts(body, root, seen):
    """Check actual receipt and independent harness readback, preserving semantics."""
    artifacts = []
    for receipt in body["artifacts"]:
        artifact_id = receipt["artifact_id"]
        assert artifact_id not in seen
        seen.add(artifact_id)
        metadata, raw = ArtifactFactory(root / "artifacts").retrieve(artifact_id)
        assert metadata == receipt
        assert metadata["task_id"] == body["workflow_run_id"]
        assert sha256(raw).hexdigest() == receipt["sha256"]
        report = json.loads(raw)
        assert report.pop("run_id") == body["workflow_run_id"]
        stable_metadata = {k: v for k, v in metadata.items()
                           if k not in ("artifact_id", "task_id", "timestamp", "sha256", "bytes")}
        artifacts.append({"metadata": stable_metadata, "report": report})
    return artifacts


def observation(body, artifacts):
    result = deepcopy(body)
    result.pop("workflow_run_id")
    result["artifacts"] = artifacts
    result["metrics"].pop("elapsed_seconds")
    for task in result["tasks"].values():
        task.pop("seconds", None)
        if isinstance(task.get("result"), dict) and "artifact" in task["result"]:
            task["result"]["artifact"] = artifacts[0]["metadata"]
    return result


def api():
    application = FastAPI()
    application.include_router(operational_workflows.router)
    return application


def run_episode(family, template, sequence, adaptive, repeat):
    rows = []
    seen = set()
    episode = Episode(template, adaptive=adaptive)
    module = forecast_workflow if template == forecast_workflow.TEMPLATE else operational_workflows
    with tempfile.TemporaryDirectory(prefix="orqevia-cellular-product-") as temp:
        root = Path(temp)
        with patch.dict(os.environ, {"ORQEVIA_DATA_DIR": temp, "ORQEVIA_SPINE_TOKEN": TOKEN,
                                    "ORQEVIA_OPEN_ACCESS": "0", "ORQEVIA_OTEL_ENABLED": "0"}):
            try:
                with TestClient(api()) as client, patch.object(module, "execute", episode), \
                     patch.object(forecast_workflow, "fetch_world_unemployment",
                                  side_effect=AssertionError("Live acquisition forbidden")):
                    ledger = action_ledger()
                    for revision, (event, body) in enumerate(sequence):
                        cpu, wall = time.process_time_ns(), time.perf_counter_ns()
                        response = client.post(ROUTE, json=body, headers=HEADERS)
                        request_ns = time.perf_counter_ns() - wall
                        assert ledger.flush(), ledger.status()
                        cpu_ns, durable_ns = time.process_time_ns() - cpu, time.perf_counter_ns() - wall
                        assert response.status_code == 201, response.text
                        output = response.json()
                        artifacts = stable_artifacts(output, root, seen)
                        assert output["metrics"]["model_calls"] == 0
                        success = output["status"] == "COMPLETED"
                        assert len(artifacts) == int(success)
                        required = set(t.operation for t in episode.graph) - set(episode.cells)
                        if success:
                            assert required <= episode.last.keys()
                            assert all(episode.last[k]["executed"] for k in required)
                        else:
                            assert episode.retained_bytes == 0
                        assert episode.retained_bytes <= len(episode.cells) * 512_000
                        rows.append({"family": family, "repeat": repeat, "revision": revision,
                                     "event": event, "mode": "adaptive" if adaptive else "fresh",
                                     "input_sha256": digest(body), "result_sha256": digest(observation(output, artifacts)),
                                     "status": output["status"], "validation": output["validation"],
                                     "artifacts": len(artifacts), "artifact_sha256": output["artifacts"][0]["sha256"] if artifacts else None,
                                     "cpu_ns": cpu_ns, "request_ns": request_ns, "durable_ns": durable_ns,
                                     "cells": episode.last, "retained_bytes": episode.retained_bytes})
                    # Genuine journal, all tasks still go through the owning executor.
                    events = [json.loads(line) for line in (root / "action-records.jsonl").read_text().splitlines()]
                    previous = "0" * 64
                    for index, entry in enumerate(events, 1):
                        check = {k: v for k, v in entry.items() if k != "sha256"}
                        assert entry["sequence"] == index and entry["previous_sha256"] == previous
                        assert sha256(json.dumps(check, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest() == entry["sha256"]
                        previous = entry["sha256"]
                    task_events = [e for e in events if e["tool"] == "workflow"]
                    assert len(task_events) == 2 * sum(len(r["cells"]) for r in rows)
                    assert sum(e["phase"] == "completed" for e in task_events) * 2 == len(task_events)
                    assert ledger.status()["dropped"] == 0
            finally:
                assert close_ledgers()
    return rows


def p95(values):
    return sorted(values)[math.ceil(len(values) * 0.95) - 1]


def summary(rows):
    result = {}
    for family, template, _ in families():
        modes = {mode: [r for r in rows if r["family"] == family and r["mode"] == mode]
                 for mode in ("fresh", "adaptive")}
        a, b = modes["fresh"], modes["adaptive"]
        assert len(a) == len(b)
        for fresh, adaptive in zip(a, b, strict=True):
            assert (fresh["repeat"], fresh["revision"], fresh["input_sha256"]) == (
                adaptive["repeat"], adaptive["revision"], adaptive["input_sha256"])
            assert fresh["result_sha256"] == adaptive["result_sha256"], (family, fresh, adaptive)
        cells = Episode(template, adaptive=False).cells
        def executed(records):
            return sum(r["cells"].get(cell, {}).get("executed", False) for r in records for cell in cells)
        def runs(records, field):
            return sum(r[field] for r in records)
        changed = {mode: [r for r in records if r["event"] not in {"replay", "expected-only", "source-metadata", "row-order"}]
                   for mode, records in modes.items()}
        ratios = {"cpu": runs(b, "cpu_ns") / runs(a, "cpu_ns"),
                  "p95_request_wall": p95([r["request_ns"] for r in b]) / p95([r["request_ns"] for r in a]),
                  "changed_cpu": runs(changed["adaptive"], "cpu_ns") / runs(changed["fresh"], "cpu_ns")}
        reduction = 1 - executed(b) / executed(a)
        passed = {"exact_outcome_and_report_parity": True, "fresh_required_handler_and_artifact_rate": True,
                  "minimum_eligible_handler_reduction": reduction >= GATES["minimum_eligible_handler_reduction"],
                  "maximum_total_process_cpu_ratio": ratios["cpu"] <= GATES["maximum_total_process_cpu_ratio"],
                  "maximum_p95_request_wall_ratio": ratios["p95_request_wall"] <= GATES["maximum_p95_request_wall_ratio"],
                  "maximum_changed_request_cpu_ratio": ratios["changed_cpu"] <= GATES["maximum_changed_request_cpu_ratio"]}
        result[family] = {"paired_revisions": len(a), "eligible_executions_fresh": executed(a),
                          "eligible_executions_adaptive": executed(b), "eligible_reduction": reduction,
                          "fresh": {"cpu_ms": runs(a, "cpu_ns") / 1e6, "wall_p95_ms": p95([r["request_ns"] for r in a]) / 1e6,
                                    "durable_wall_ms": runs(a, "durable_ns") / 1e6, "artifacts": runs(a, "artifacts")},
                          "adaptive": {"cpu_ms": runs(b, "cpu_ns") / 1e6, "wall_p95_ms": p95([r["request_ns"] for r in b]) / 1e6,
                                       "durable_wall_ms": runs(b, "durable_ns") / 1e6, "artifacts": runs(b, "artifacts")},
                          "ratios": ratios, "gates": passed, "qualified": all(passed.values()),
                          "peak_retained_serialized_bytes": max(r["retained_bytes"] for r in b)}
    return result


def main():
    rows = []
    for repeat in range(REPEATS):
        for family, template, sequence in families():
            for adaptive in (False, True) if repeat % 2 == 0 else (True, False):
                rows.extend(run_episode(family, template, sequence, adaptive, repeat))
        print(f"Completed paired repetition {repeat + 1}/{REPEATS}", flush=True)
    output = {"gates": GATES, "repeat_count": REPEATS, "canonical_source": "87822683a457530b4d1c1807e27f42f0ccf6e1b2",
              "parent": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
              "source_sha256": {p: sha256((ROOT / p).read_bytes()).hexdigest() for p in SOURCE_FILES},
              "python": platform.python_version(), "platform": platform.platform(),
              "rows": rows, "summary": summary(rows)}
    Path(sys.argv[1]).write_text(json.dumps(output, indent=2, sort_keys=True) + "\n")
    print(json.dumps(output["summary"], indent=2))


if __name__ == "__main__":
    main()
