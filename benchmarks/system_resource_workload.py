"""Synthetic HTTP workload for the isolated ORQEVIA core-stack qualification."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import ssl
import time
import urllib.error
import urllib.request

from run_production_control import cases, ready, request, require

BACKEND = "http://127.0.0.1:8000"
INTERFACE = "https://interface:8443"
PIF_PATH = "/api/collective/v1/intelligence/pif"
SAMPLES = 2000
STEPS = 30
SCENARIOS = 12


def sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def credentials():
    owner = hashlib.sha256(os.environ["ORQEVIA_PWA_OWNER_ACCOUNT_ID"].encode()).hexdigest()
    return {
        "Authorization": "Bearer " + os.environ["ORQEVIA_SPINE_TOKEN"],
        "X-ORQEVIA-Owner": owner,
        "X-ORQEVIA-Actor": "system-resource-qualification",
        "Content-Type": "application/json",
    }


def call(url, *, body=None, headers=None, context=None, expected=200):
    handlers = [urllib.request.ProxyHandler({})]
    if context is not None:
        handlers.append(urllib.request.HTTPSHandler(context=context))
    opener = urllib.request.build_opener(*handlers)
    payload = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(url, data=payload, headers=headers or {})
    try:
        response = opener.open(req, timeout=30)
    except urllib.error.HTTPError as exc:
        response = exc
    with response:
        require(response.status == expected, f"Unexpected HTTP status {response.status}, expected {expected}")
        raw = response.read(32 * 1024 * 1024 + 1)
        require(len(raw) <= 32 * 1024 * 1024, "Fixture response exceeded bounded reader")
        return raw, response.headers


def interface_read(context, path):
    raw, headers = call(INTERFACE + path, context=context)
    require(headers.get("Strict-Transport-Security", "").startswith("max-age="))
    require(headers.get("X-ORQEVIA-Protocol") == "orqevia.interface.v1")
    require(bool(raw))
    if path == "/pwa/":
        require(b"ORQEVIA" in raw.upper())
    return len(raw)


def observe_empty_model_runtime():
    for path in ("/api/tags", "/api/ps"):
        body, _ = call("http://ollama:11434" + path)
        require(json.loads(body) == {"models": []}, "Model runtime is not empty")
    body, _ = call("http://ollama:11434/api/version")
    version = json.loads(body)["version"]
    require(isinstance(version, str) and bool(version))
    return version


def prepare():
    from app.background_admission import BackgroundAdmission
    from app.pif.core import History, Observation
    from app.pif.service import PIFService

    path = Path(os.environ["ORQEVIA_COMPUTE_QUEUE_DB"])
    require(path == Path("/data/compute-queue.db") and path.is_file())
    admission = BackgroundAdmission(path)
    admission.install_paused(actor="QUALIFICATION", reason="Synthetic core-stack qualification")
    pause = admission.state()
    require(pause["paused"] and pause["database_trigger_installed"])
    owner = credentials()["X-ORQEVIA-Owner"]
    scope = hashlib.sha256(("personal:" + owner).encode()).hexdigest()
    epoch = datetime(2026, 10, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(80):
        states = ("pending", "running", "failed" if i % 4 == 0 else "completed")
        observations = tuple(
            Observation(state, (epoch + timedelta(days=i, seconds=j)).isoformat(), f"fixture-{i}-{j}")
            for j, state in enumerate(states)
        )
        rows.append(History(f"fixture-{i}", observations, "fixture"))
    service = PIFService(tenant_id="owner:" + scope)
    result = service.fit_history(
        rows,
        states=("pending", "running", "completed", "failed"),
        absorbing_states=("completed", "failed"),
        allowed_edges=(
            ("pending", "running"),
            ("running", "completed"),
            ("running", "failed"),
            ("completed", "completed"),
            ("failed", "failed"),
        ),
        alpha=0,
        source_revision=os.environ["ORQEVIA_RUNTIME_REVISION"],
    )
    require(result["status"] == "SHADOW")
    require(result["grants_execution_authority"] is False)
    context = ssl.create_default_context(cafile="/qualification-ca.crt")
    interface_read(context, "/pwa/")
    version = observe_empty_model_runtime()
    ready()
    auth = credentials()
    endpoint = BACKEND + PIF_PATH + "/scenario"
    call(endpoint, body={"steps": 2, "samples": 1}, headers={"Content-Type": "application/json"}, expected=401)
    for invalid in (
        {"steps": 30, "samples": 2000, "retain_trajectories": "false"},
        {"steps": 1000, "samples": 1000},
        {"samples": 10001},
    ):
        call(endpoint, body=invalid, headers=auth, expected=422)
    print(json.dumps({"model_version": result["model_version"], "ollama_version": version, "denials": 4}))


def deterministic_lane():
    timings = []
    seen = set()
    for operation, value, expected in cases():
        started = time.perf_counter_ns()
        status, raw, _ = request(
            "/control/api/objectives",
            "POST",
            {
                "objective": "Verify isolated system-resource endpoint",
                "context": value,
                "capability": "responsibility.a02",
                "deterministic_operation": operation,
            },
        )
        require(status == 202)
        identifier = json.loads(raw)["id"]
        require(identifier not in seen, "Duplicate objective")
        seen.add(identifier)
        status, raw, _ = request("/control/api/objectives/" + identifier)
        task = json.loads(raw)
        require(status == 200 and task["state"] == "COMPLETED")
        dispatch = task["steps"][0]["dispatch"]
        require(dispatch["state"] == "COMPLETED" and dispatch["model_calls"] == 0)
        artifact = dispatch["artifact"]
        require(artifact["task_id"] == identifier and artifact["type"] == "json")
        require(artifact["validation_state"] == "STRUCTURE_VALIDATED")
        status, raw, headers = request("/control/api/artifacts/" + artifact["artifact_id"])
        require(headers["Content-Disposition"] == "attachment")
        require(status == 200 and hashlib.sha256(raw).hexdigest() == artifact["sha256"])
        require(json.loads(raw) == expected)
        timings.append(time.perf_counter_ns() - started)
    require(len(timings) == 50)
    return {"timings_ns": timings, "passed": len(timings), "model_calls": 0}


def scenario_lane(retain):
    headers = credentials()
    times = []
    bytes_read = 0
    summaries = []
    identifiers = set()
    for seed in range(SCENARIOS):
        started = time.perf_counter_ns()
        raw, _ = call(
            BACKEND + PIF_PATH + "/scenario",
            body={
                "start": "pending",
                "steps": STEPS,
                "samples": SAMPLES,
                "seed": seed,
                "retain_trajectories": retain,
            },
            headers=headers,
        )
        result = json.loads(raw)["data"]
        require(result["status"] == "SHADOW" and result["grants_execution_authority"] is False)
        require(result["model_provenance"]["evidence_kinds"] == ["fixture"])
        trace = result["trace_id"]
        require(trace not in identifiers)
        identifiers.add(trace)
        payload = result["data"]["simulation"]
        require(payload["samples"] == SAMPLES and payload["seed"] == seed)
        require(
            payload["analytic_distribution"] == {"pending": 0.0, "running": 0.0, "completed": 0.75, "failed": 0.25}
        )
        if retain:
            require(len(payload["trajectories"]) == SAMPLES)
            require(all(len(row) == STEPS + 1 for row in payload["trajectories"]))
        else:
            require(payload["trajectories"] == [])
        evidence, _ = call(BACKEND + PIF_PATH + "/evidence/" + trace, headers=headers)
        receipt = json.loads(evidence)["data"]
        require(receipt["status"] == "AVAILABLE" and receipt["data"] == result)
        summaries.append(sha({**payload, "trajectories": []}))
        bytes_read += len(raw) + len(evidence)
        times.append(time.perf_counter_ns() - started)
    return {"timings_ns": times, "passed": len(times), "summary_sha256": summaries, "response_bytes": bytes_read}


def interface_lane():
    context = ssl.create_default_context(cafile="/qualification-ca.crt")
    timings = []
    bytes_read = 0
    for _ in range(12):
        for path in ("/pwa/", "/pwa/app.mjs"):
            started = time.perf_counter_ns()
            bytes_read += interface_read(context, path)
            timings.append(time.perf_counter_ns() - started)
    return {"timings_ns": timings, "passed": len(timings), "response_bytes": bytes_read}


def workload(retain):
    started = time.perf_counter_ns()
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = (
            pool.submit(deterministic_lane),
            pool.submit(scenario_lane, retain),
            pool.submit(interface_lane),
        )
        deterministic, simulation, interface = (future.result() for future in futures)
    elapsed = time.perf_counter_ns() - started
    version = observe_empty_model_runtime()
    print(
        json.dumps(
            {
                "retain_trajectories": retain,
                "elapsed_ns": elapsed,
                "deterministic": deterministic,
                "simulation": simulation,
                "interface": interface,
                "ollama_version": version,
                "models_installed_or_loaded": 0,
            }
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("prepare", "retain", "compact"))
    args = parser.parse_args()
    if args.operation == "prepare":
        prepare()
    else:
        workload(args.operation == "retain")
