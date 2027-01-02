"""Isolated resource-policy/ownership cases; never call a model or production DB."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
import copy
import json
import math
import subprocess
import sys
import threading
import time

import psutil
import pytest

from app.background_admission import BackgroundAdmission
from app.job_queue import JobQueue, Provider, QueuePolicy
from app.resource_guardian import MODES, Observation, Profile, ResourceGuardian, Workload
from app.resource_process import connect, run_guarded

MIB = 1048576
GIB = 1024 * MIB


def profile():
    # Synthetic envelope is explicit fixture data, never measured ABEX capacity.
    return Profile(
        {
            "schema": "abex.resource-profile.v1",
            "mode": "Balanced",
            "evidence": ["SYNTHETIC_TEST_ONLY"],
            "hardware": {
                "logical_processors": 8,
                "host_memory_bytes": 16 * GIB,
                "runtime_memory_bytes": 8 * GIB,
                "disk_bytes": 100 * GIB,
            },
            "reserve_fractions": {"host_memory": 0.2, "runtime_memory": 0.1, "disk": 0.1},
            "thresholds": {"cpu_busy_percent": 85, "cpu_recovery_percent": 65, "temperature_c": 90},
            "freshness_seconds": 150,
            "qualified_concurrency": {"inference": 1, "tools": 2, "build": 1},
            "model_memory_bytes": {"gemma3:12b": 128 * MIB},
            "modes": {
                mode: {
                    "inference": 1,
                    "tools": 1 if mode in ["Eco", "HOME_ECO", "ULTRA_ECO", "Recovery"] else 2,
                    "build": 1,
                }
                for mode in MODES
            },
        }
    )


def observation():
    return Observation(time.time(), 12 * GIB, 10, runtime_available_bytes=7 * GIB, disk_available_bytes=90 * GIB)


def guardian():
    return ResourceGuardian(profile(), sampler=lambda _: observation())


def stub_runtime_response(monkeypatch, runtime):
    """Expose only this test's mutable in-memory model inventory."""
    from contextlib import contextmanager
    import io
    from types import SimpleNamespace

    @contextmanager
    def response(request, **kwargs):
        result = io.BytesIO(json.dumps(runtime).encode())
        result.status = 200
        yield result

    monkeypatch.setattr(
        "urllib.request.build_opener", lambda *handlers: SimpleNamespace(open=response)
    )


def test_runtime_drift_cannot_borrow_previously_qualified_memory(monkeypatch):
    from app.resource_guardian import capture_runtime_identity

    data = copy.deepcopy(profile().data)
    data.update(
        require_runtime_identity=True,
        qualified_runtime_version="measured",
        qualified_context_tokens=131072,
        qualified_output_tokens=32768,
        model_digests={"gemma3:12b": "a" * 64},
    )
    policy = Profile(data)
    runtime = {"version": "measured", "models": [{"name": "gemma3:12b", "digest": "a" * 64}]}

    stub_runtime_response(monkeypatch, runtime)
    assert capture_runtime_identity(policy) is True
    runtime["models"][0]["digest"] = "b" * 64
    assert capture_runtime_identity(policy) is False
    work = Workload("inference", 128 * MIB, inference=True, model="gemma3:12b")
    denied = policy.decide(replace(observation(), runtime_identity_valid=False), work)
    assert not denied.admitted and denied.reason == "MODEL_RUNTIME_QUALIFICATION_MISMATCH"
    assert policy.decide(replace(observation(), runtime_identity_valid=True), work).admitted


def test_modes_cannot_raise_measured_ceiling_or_invent_gpu():
    p = profile()
    for mode in MODES:
        result = p.decide(observation(), Workload("inference", 128 * MIB, inference=True, priority=100), mode=mode)
        assert result.concurrency == 1
        assert "temperature" in result.unknown_metrics
    gpu = p.decide(observation(), Workload("tools", 128 * MIB, gpu_memory_bytes=MIB))
    assert not gpu.admitted and gpu.reason == "GPU_CAPACITY_UNVERIFIED"


def test_precharged_vm_memory_is_not_reserved_twice_against_windows():
    data = copy.deepcopy(profile().data)
    data.update(runtime_host_memory_ceiling_bytes=8 * GIB, runtime_host_overhead_reserve_bytes=128 * MIB)
    policy = Profile(data)
    current = replace(observation(), host_available_bytes=4 * GIB, runtime_host_resident_bytes=8 * GIB)
    local = Workload("inference", 3 * GIB, inference=True, model="gemma3:12b")
    assert policy.decide(current, local).admitted
    assert policy.decide(replace(current, commit_available_bytes=256 * MIB), local).admitted
    assert policy.decide(replace(current, commit_available_bytes=64 * MIB), local).admitted
    partial = replace(
        current, host_available_bytes=5 * GIB, runtime_host_resident_bytes=6 * GIB, runtime_available_bytes=4 * GIB
    )
    assert policy.decide(replace(partial, commit_available_bytes=1536 * MIB), local).admitted
    assert not policy.decide(replace(partial, commit_available_bytes=1024 * MIB), local).admitted
    assert not policy.decide(replace(current, runtime_host_resident_bytes=None), local).admitted
    assert not policy.decide(replace(current, runtime_host_resident_bytes=GIB), local).admitted
    assert not policy.decide(replace(current, host_available_bytes=2 * GIB), local).admitted
    # The same Windows receipt cannot grant native tools VM reuse, or replace
    # the separate full Linux memory calculation.
    assert not policy.decide(current, Workload("tools", 3 * GIB)).admitted
    assert not policy.decide(replace(current, runtime_available_bytes=GIB), local).admitted


def test_calibrated_memory_recovery_keeps_the_reserve_and_cpu_hysteresis():
    data = copy.deepcopy(profile().data)
    data["thresholds"]["memory_recovery_multiplier"] = 1.05
    policy = Profile(data)
    current = replace(observation(), host_available_bytes=int(3.5 * GIB))
    work = Workload("tools", MIB)
    assert policy.decide(current, work, recovering=True).admitted
    assert not profile().decide(current, work, recovering=True).admitted
    assert not policy.decide(replace(current, cpu_percent=70), work, recovering=True).admitted
    assert not policy.decide(replace(current, host_available_bytes=3 * GIB), work, recovering=True).admitted


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"host_available_bytes": GIB}, "WAITING_FOR_HOST_MEMORY"),
        ({"runtime_available_bytes": 128 * MIB}, "WAITING_FOR_RUNTIME_MEMORY"),
        ({"cpu_percent": 95}, "WAITING_FOR_CPU_CAPACITY"),
        ({"temperature_c": 94}, "OBSERVED_THERMAL_PRESSURE"),
        ({"captured_at": time.time() - 1000}, "RESOURCE_OBSERVATION_STALE"),
        ({"cpu_percent": math.nan}, "RESOURCE_OBSERVATION_INVALID"),
        ({"host_available_bytes": None}, "HOST_CAPACITY_UNKNOWN"),
        ({"commit_available_bytes": MIB}, "WAITING_FOR_COMMIT_CAPACITY"),
        ({"disk_available_bytes": GIB}, "WAITING_FOR_DISK_CAPACITY"),
    ],
)
def test_pressure_defers_new_work_without_changing_running_work(change, reason):
    result = profile().decide(replace(observation(), **change), Workload("inference", 128 * MIB, inference=True))
    assert not result.admitted and result.reason == reason and result.recovering


def test_recovery_requires_hysteresis_and_then_clears():
    p = profile()
    work = Workload("tools", 64 * MIB)
    assert p.decide(replace(observation(), cpu_percent=75), work, recovering=True).reason == "RECOVERY_HYSTERESIS"
    cleared = p.decide(observation(), work, recovering=True)
    assert cleared.admitted and not cleared.recovering and cleared.effective_mode == "Balanced"


def test_owner_pause_applies_to_inference_and_never_to_safe_tools():
    p = profile()
    sample = observation()
    assert (
        p.decide(sample, Workload("inference", 128 * MIB, priority=25, inference=True), owner_paused=True).reason
        == "OWNER_BACKGROUND_PAUSED"
    )
    assert p.decide(sample, Workload("tools", 64 * MIB, priority=25), owner_paused=True).admitted


def test_modes_persist_without_clearing_owner_pause(tmp_path):
    g = guardian()
    path = tmp_path / "jobs.db"
    queue = JobQueue(path, guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Isolated fixture")
    for mode in MODES:
        with queue.connect() as db:
            g.set_mode(db, mode)
            assert g.status(db)["mode"] == mode
            assert tuple(db.execute("SELECT paused,generation FROM compute_background_admission").fetchone()) == (1, 0)


@pytest.mark.parametrize("requested_model", ["", "gemma3:12b"])
def test_routed_model_budget_uses_actual_provider_without_changing_requested_job(tmp_path, requested_model):
    g = guardian()
    path = tmp_path / "routed.db"
    queue = JobQueue(path, guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture initial state")
    provider = Provider("ollama-deep", "local", "gemma3:12b", 4096, 0, 1)
    job = queue.submit(
        agent="a17",
        prompt="deterministic fixture",
        model=requested_model,
        model_role="deep",
        priority="high",
        ram_mb=128,
    )
    claimed = queue.claim_direct(job["id"], [provider])
    assert claimed is not None
    assert claimed["provider"] == provider.name
    assert claimed["model"] == requested_model
    with queue.connect() as db:
        assert tuple(db.execute("SELECT paused,generation FROM compute_background_admission").fetchone()) == (1, 0)


def resident_fixture():
    from app.resource_guardian import resident_credit

    data = copy.deepcopy(profile().data)
    data.update(
        model_memory_bytes={"gemma3:12b": 6 * GIB},
        model_digests={"gemma3:12b": "a" * 64},
        qualified_context_tokens=8192,
        resident_base_reserve_bytes=128 * MIB,
    )
    p = Profile(data)
    model = [
        {
            "name": "gemma3:12b",
            "digest": "a" * 64,
            "context_length": 8192,
            "expires_at": datetime.fromtimestamp(time.time() + 120, timezone.utc).isoformat(),
        }
    ]
    return p, model, resident_credit


@pytest.mark.parametrize("malformed", [False, True])
def test_resident_capture_uses_bounded_strict_wire_and_preserves_full_budget(tmp_path, monkeypatch, malformed):
    import io
    from types import SimpleNamespace
    from app import settings
    from app.resource_guardian import capture_resident_credit

    p, model, _ = resident_fixture()
    data = copy.deepcopy(p.data)
    data["resident_memory_path"] = str(tmp_path)
    p = Profile(data)
    (tmp_path / "memory.current").write_text(str(5 * GIB + 384 * MIB), encoding="ascii")
    (tmp_path / "memory.stat").write_text(f"inactive_file {256 * MIB}\n", encoding="ascii")
    monkeypatch.setattr(settings, "SETTINGS", SimpleNamespace(context_tokens=8192, ollama_base_url="http://ollama:11434"))
    raw = json.dumps({"models": model}).encode()
    payloads = [raw, b'{"models":[],' + raw[1:] if malformed else raw]
    calls = []

    def open_response(request, timeout):
        assert request.full_url == "http://ollama:11434/api/ps" and timeout == 0.5
        response = io.BytesIO(payloads[len(calls)])
        response.status = 200
        calls.append(request.full_url)
        return response

    monkeypatch.setattr("urllib.request.build_opener", lambda *handlers: SimpleNamespace(open=open_response))
    expected = (None, 0) if malformed else ("gemma3:12b", 5 * GIB)
    assert capture_resident_credit(p) == expected
    assert len(calls) == 2


def test_verified_warm_model_is_not_counted_twice_or_credited_to_other_work():
    p, model, validate = resident_fixture()
    name, credit = validate(p, model, model, 5 * GIB + 384 * MIB, {"inactive_file": 256 * MIB})
    assert name == "gemma3:12b" and credit == 5 * GIB
    sample = replace(
        observation(),
        host_available_bytes=5 * GIB,
        runtime_available_bytes=3 * GIB,
        resident_model=name,
        resident_credit_bytes=credit,
    )
    work = Workload("inference", 6 * GIB, inference=True, model=name)
    assert p.decide(sample, work).admitted
    assert not p.decide(replace(sample, resident_credit_bytes=0), work).admitted
    assert not p.decide(sample, replace(work, model="other-model")).admitted
    assert not p.decide(sample, replace(work, lane="tools", inference=False)).admitted
    assert not p.decide(sample, work, reserved_bytes=3 * GIB).admitted


@pytest.mark.parametrize("change", ["digest", "context", "changed", "expired", "counter"])
def test_unknown_or_changed_residency_keeps_full_memory_budget(change):
    p, model, validate = resident_fixture()
    before = copy.deepcopy(model)
    current = 5 * GIB
    if change == "digest":
        model[0]["digest"] = "b" * 64
        before = copy.deepcopy(model)
    elif change == "context":
        model[0]["context_length"] = 32768
        before = copy.deepcopy(model)
    elif change == "changed":
        model[0]["name"] = "other-model"
    elif change == "expired":
        model[0]["expires_at"] = datetime.fromtimestamp(time.time() - 1, timezone.utc).isoformat()
        before = copy.deepcopy(model)
    elif change == "counter":
        current = float("nan")
    assert validate(p, before, model, current, {"inactive_file": 0}) == (None, 0)


def test_capture_rejects_wrong_host_and_respects_field_timestamps(tmp_path):
    from app.resource_guardian import capture

    now = time.time()
    receipt = {
        "schema": "orqevia.host-metrics.v1",
        "collector_id": "abex-host-metrics-v1",
        "host_id": "fixture-host",
        "captured_at": now,
        "cpu_percent": 10,
        "field_status": {"cpu_percent": {"collection_status": "OBSERVED", "captured_at": now - 1000}},
        "memory": {"available_bytes": 12 * GIB, "captured_at": now, "collection_status": "OBSERVED"},
    }
    path = tmp_path / "host.json"
    path.write_text(json.dumps(receipt))
    data = copy.deepcopy(profile().data)
    data.update(host_metrics_path=str(path), host_id="fixture-host")
    sample = capture(Profile(data))
    assert sample.cpu_percent is None
    assert not profile().decide(sample, Workload("tools", MIB)).admitted
    data["host_id"] = "different-host"
    with pytest.raises(ValueError, match="identity mismatch"):
        capture(Profile(data))


def test_native_busy_time_is_named_fresh_and_falls_back_when_unavailable(tmp_path):
    from app.resource_guardian import capture

    now = time.time()
    data = copy.deepcopy(profile().data)
    path = tmp_path / "host.json"
    data["host_metrics_path"] = str(path)
    host = {
        "schema": "orqevia.host-metrics.v1",
        "collector_id": "abex-host-metrics-v1",
        "captured_at": now,
        "boot_id": "fixture-boot",
        "cpu_percent": 95,
        "field_status": {"cpu_percent": {"collection_status": "OBSERVED", "captured_at": now}},
        "memory": {"available_bytes": 12 * GIB, "collection_status": "OBSERVED", "captured_at": now},
        "resource_cpu": {
            "percent": 15,
            "collection_status": "OBSERVED",
            "captured_at": now,
            "boot_id": "fixture-boot",
            "source": "Get-Counter/Processor(_Total).PercentProcessorTime",
        },
    }
    path.write_text(json.dumps(host))
    sample = capture(Profile(data))
    assert sample.cpu_percent == 15 and sample.cpu_source.startswith("Get-Counter/")
    host["resource_cpu"]["captured_at"] = now - 1000
    path.write_text(json.dumps(host))
    assert capture(Profile(data)).cpu_percent == 95
    host["resource_cpu"]["captured_at"] = now
    host["resource_cpu"]["boot_id"] = "other-boot"
    path.write_text(json.dumps(host))
    assert capture(Profile(data)).cpu_percent == 95


def test_restarting_guardian_and_changing_modes_preserves_owner_resume(tmp_path):
    g = guardian()
    path = tmp_path / "resumed.db"
    queue = JobQueue(path, guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    restarted = JobQueue(path, guardian=g)
    for mode in MODES:
        with restarted.connect() as db:
            g.set_mode(db, mode)
            assert tuple(db.execute("SELECT paused,generation FROM compute_background_admission").fetchone()) == (0, 1)


def test_direct_resource_waiter_runs_when_capacity_is_released(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_DATA_DIR", str(tmp_path / "api"))
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(tmp_path / "api-default.db"))
    from app import compute_queue_api as api

    g = guardian()
    queue = JobQueue(tmp_path / "event-driven.db", guardian=g)
    BackgroundAdmission(queue.db_path).install_paused(actor="TEST", reason="Fixture")
    provider = Provider("ollama-deep", "local", "gemma3:12b", 4096, 0, 1)
    first = queue.submit(agent="a17", prompt="fixture", model_role="deep", priority="high", ram_mb=128)
    second = queue.submit(agent="a18", prompt="fixture", model_role="deep", priority="high", ram_mb=128)
    assert queue.claim_direct(first["id"], [provider])
    attempted, completed = threading.Event(), threading.Event()
    stop = threading.Event()

    def run(identifier):
        claimed = queue.claim_direct(identifier, [provider])
        attempted.set()
        if claimed:
            queue.finish(identifier, result="deterministic fixture result")
            completed.set()
        return bool(claimed)

    monkeypatch.setattr(api, "queue", queue)
    monkeypatch.setattr(api, "_direct_stop", stop)
    monkeypatch.setattr(api, "_direct_launch_active", False)
    monkeypatch.setattr(api, "_run_direct", run)
    worker = threading.Thread(target=api._direct_reap_loop)
    worker.start()
    try:
        assert attempted.wait(2)
        assert queue.get(second["id"])["status"] == "queued"
        queue.finish(first["id"], result="first complete")
        assert completed.wait(2), "The admitted successor must not wait for the15second fallback poll"
        assert queue.get(second["id"])["status"] == "completed"
    finally:
        stop.set()
        queue.wake.set()
        worker.join(2)
        assert not worker.is_alive()


def test_direct_and_worker_claims_both_observe_pressure(tmp_path):
    g = ResourceGuardian(profile(), sampler=lambda _: replace(observation(), host_available_bytes=GIB))
    queue = JobQueue(tmp_path / "jobs.db", guardian=g)
    job = queue.submit(agent="a17", prompt="fixture", model="gemma3:12b", ram_mb=128)
    provider = Provider("local", "local", "gemma3:12b", 32768, 0, 4)
    assert queue.claim_direct(job["id"], [provider]) is None
    assert queue.claim("worker", [provider]) is None
    assert queue.get(job["id"])["status"] == "queued"
    with queue.connect() as db:
        assert db.execute("SELECT count(*) FROM compute_resource_decisions").fetchone()[0] == 1


def test_independent_connections_cannot_exceed_one_inference_slot(tmp_path):
    path = tmp_path / "jobs.db"
    policy = QueuePolicy(global_concurrency=4, coordinated=True)
    queues = [JobQueue(path, policy, guardian=guardian()) for _ in range(4)]
    for agent in ["a17", "a18", "a19", "a20"]:
        queues[0].submit(agent=agent, prompt="fixture", model="gemma3:12b", ram_mb=128)
    barrier = threading.Barrier(4)
    provider = Provider("local", "local", "gemma3:12b", 32768, 0, 4)

    def claim(queue):
        barrier.wait()
        return queue.claim("fixture", [provider])

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(claim, queues))
    assert sum(value is not None for value in results) == 1
    assert sum(job["status"] == "queued" for job in queues[0].list()) == 3


def test_unqualified_model_memory_does_not_become_an_inference_claim(tmp_path):
    g = guardian()
    g.profile.data["model_memory_bytes"] = {}
    queue = JobQueue(tmp_path / "jobs.db", guardian=g)
    job = queue.submit(agent="a17", prompt="fixture", model="gemma3:12b", ram_mb=128)
    assert queue.claim_direct(job["id"], [Provider("local", "local", "gemma3:12b", 32768, 0, 1)]) is None
    with queue.connect() as db:
        assert (
            db.execute("SELECT reason FROM compute_resource_decisions").fetchone()[0]
            == "MODEL_MEMORY_BUDGET_UNQUALIFIED"
        )


def test_owned_process_executes_once_and_rejects_identity_conflict(tmp_path):
    g = guardian()
    db = tmp_path / "jobs.db"
    output = tmp_path / "counter.txt"
    command = [
        sys.executable,
        "-c",
        "from pathlib import Path; import sys,time; p=Path(sys.argv[1]); p.write_text(p.read_text()+'x' if p.exists() else 'x'); time.sleep(.1)",
        str(output),
    ]
    options = dict(
        workload=Workload("tools", 128 * MIB), work_key="owned:test:1", timeout_seconds=3, output=subprocess.DEVNULL
    )
    first = run_guarded(g, db, command, **options)
    second = run_guarded(g, db, command, **options)
    assert first["status"] == "COMPLETED" and second["replayed"]
    assert output.read_text() == "x"
    with pytest.raises(ValueError, match="conflicts"):
        run_guarded(g, db, [sys.executable, "-c", "pass"], **options)
    with connect(db) as connection:
        assert (
            connection.execute("SELECT count(*) FROM compute_resource_permits WHERE state='RUNNING'").fetchone()[0] == 0
        )


@pytest.mark.parametrize("cancel", ["timeout", "event", "memory"])
def test_only_owned_child_is_cancelled_and_capacity_released(tmp_path, cancel):
    event = threading.Event()
    if cancel == "event":
        event.set()
    g = guardian()
    db = tmp_path / "jobs.db"
    result = run_guarded(
        g,
        db,
        [sys.executable, "-c", "import time; time.sleep(5)"],
        workload=Workload("tools", 1 if cancel == "memory" else 128 * MIB),
        work_key="cancel:" + cancel,
        timeout_seconds=0.15 if cancel == "timeout" else 3,
        cancel_event=event,
        output=subprocess.DEVNULL,
    )
    assert (
        result["status"]
        == {"timeout": "EXECUTION_TIMEOUT", "event": "CANCELLED", "memory": "DECLARED_MEMORY_BUDGET_EXCEEDED"}[cancel]
    )
    with connect(db) as connection:
        assert (
            connection.execute(
                "SELECT count(*) FROM compute_resource_permits WHERE state IN ('RESERVED','RUNNING')"
            ).fetchone()[0]
            == 0
        )
    assert psutil.pid_exists(psutil.Process().pid)


def test_live_orphan_lease_is_not_freed_or_killed(tmp_path):
    g = guardian()
    db = tmp_path / "jobs.db"
    current = psutil.Process()
    with connect(db) as connection:
        g.install(connection)
        connection.execute(
            "INSERT INTO compute_resource_permits VALUES(?,?,?,?,?,?,?,?,?)",
            (
                "fixture-orphan",
                "build",
                128 * MIB,
                1,
                current.pid,
                current.create_time(),
                "RUNNING",
                time.time() - 100,
                time.time() - 200,
            ),
        )
    result = run_guarded(
        g,
        db,
        [sys.executable, "-c", "pass"],
        workload=Workload("build", 128 * MIB),
        work_key="orphan-check",
        timeout_seconds=3,
        output=subprocess.DEVNULL,
    )
    assert result["status"] == "DEFERRED"
    assert result["decision"]["reason"] == "QUALIFIED_LANE_CAPACITY"
    assert current.is_running()


@pytest.mark.parametrize("exit_code", [0, 7])
def test_fast_exit_has_a_terminal_record_not_a_startup_failure(tmp_path, exit_code):
    g = guardian()
    db = tmp_path / "jobs.db"
    result = run_guarded(
        g,
        db,
        [sys.executable, "-c", f"raise SystemExit({exit_code})"],
        workload=Workload("tools", 128 * MIB),
        work_key="fast:" + str(exit_code),
        timeout_seconds=3,
        output=subprocess.DEVNULL,
    )
    assert result["exit_code"] == exit_code
    assert result["status"] == ("COMPLETED" if exit_code == 0 else "FAILED")


def test_outcome_is_not_double_counted_and_queue_wait_is_excluded(tmp_path):
    g = guardian()
    db = tmp_path / "jobs.db"
    now = time.time()
    with connect(db) as connection:
        g.install(connection)
        job = {
            "id": "one-attempt",
            "attempts": 1,
            "task_class": "fixture",
            "model": "fixture",
            "started_at": "2020-01-01T00:00:00+00:00",
            "timings_json": '{"admitted_at":' + str(now - 2) + "}",
        }
        g.record_outcome(connection, job, 0)
        g.record_outcome(connection, job, 0)
        values = g.estimates(connection)
        assert len(values) == 1 and values[0]["samples"] == 1
        assert 1.9 < values[0]["mean_seconds"] < 3


def test_unpersisted_child_identity_is_not_released_by_a_clock(tmp_path):
    g = guardian()
    db = tmp_path / "jobs.db"
    with connect(db) as connection:
        g.install(connection)
        connection.execute(
            "INSERT INTO compute_resource_permits VALUES(?,?,?,?,?,?,?,?,?)",
            ("uncertain-spawn", "build", 128 * MIB, 1, None, None, "RESERVED", time.time() - 100, time.time() - 200),
        )
    result = run_guarded(
        g,
        db,
        [sys.executable, "-c", "pass"],
        workload=Workload("build", 128 * MIB),
        work_key="uncertain-check",
        timeout_seconds=3,
        output=subprocess.DEVNULL,
    )
    assert result["status"] == "DEFERRED"
    with connect(db) as connection:
        assert g.status(connection)["active_tool_permits"][0]["id"] == "uncertain-spawn"


def test_failed_cancellation_retains_ownership_until_process_exit(tmp_path, monkeypatch):
    import app.resource_process as adapter

    g = guardian()
    db = tmp_path / "jobs.db"

    def unavailable(_):
        raise PermissionError("SYNTHETIC_TEST_ONLY")

    monkeypatch.setattr(adapter, "_stop_owned", unavailable)
    result = run_guarded(
        g,
        db,
        [sys.executable, "-c", "import time;time.sleep(.4)"],
        workload=Workload("tools", 128 * MIB),
        work_key="cancel-not-settled",
        timeout_seconds=0.03,
        output=subprocess.DEVNULL,
    )
    assert result["status"] == "CANCELLATION_PENDING"
    with connect(db) as connection:
        row = connection.execute("SELECT pid,state FROM compute_resource_permits").fetchone()
        assert row["state"] == "RUNNING"
        child_pid = row["pid"]
    try:
        psutil.Process(child_pid).wait(timeout=2)
    except psutil.NoSuchProcess:
        pass


@pytest.mark.parametrize("change", ["unpinned", "missing_digest", "invalid_name", "invalid_expiry", "invalid_stat"])
def test_resident_credit_requires_explicit_identity_and_valid_observation(change):
    p, models, validate = resident_fixture()
    data = copy.deepcopy(p.data)
    stat = {"inactive_file": 0}
    if change == "unpinned":
        data["model_digests"] = {}
        models[0].pop("digest")
        p = Profile(data)
    elif change == "missing_digest":
        models[0].pop("digest")
    elif change == "invalid_name":
        models[0]["name"] = []
    elif change == "invalid_expiry":
        models[0]["expires_at"] = 123
    elif change == "invalid_stat":
        stat = None
    assert validate(p, models, copy.deepcopy(models), 5 * GIB, stat) == (None, 0)


@pytest.mark.parametrize("invalid", ["duplicate", "missing", "bad_digest", "not_list", "bad_name"])
def test_runtime_identity_rejects_ambiguous_inventory(monkeypatch, invalid):
    from app.resource_guardian import capture_runtime_identity

    data = copy.deepcopy(profile().data)
    data.update(
        require_runtime_identity=True,
        qualified_runtime_version="measured",
        qualified_context_tokens=131072,
        qualified_output_tokens=32768,
        model_digests={"gemma3:12b": "a" * 64},
    )
    policy = Profile(data)
    models = [{"name": "gemma3:12b", "digest": "a" * 64}]
    if invalid == "duplicate":
        models.insert(0, {"name": "gemma3:12b", "digest": "b" * 64})
    elif invalid == "missing":
        models[0].pop("digest")
    elif invalid == "bad_digest":
        models[0]["digest"] = "not-a-digest"
    elif invalid == "not_list":
        models = {}
    elif invalid == "bad_name":
        models[0]["name"] = []
    runtime = {"version": "measured", "models": models}

    stub_runtime_response(monkeypatch, runtime)
    assert capture_runtime_identity(policy) is False


def test_wsl_reuse_cannot_discount_other_active_reservations():
    data = copy.deepcopy(profile().data)
    data.update(runtime_host_memory_ceiling_bytes=8 * GIB, runtime_host_overhead_reserve_bytes=128 * MIB)
    policy = Profile(data)
    current = replace(observation(), host_available_bytes=4 * GIB, runtime_host_resident_bytes=8 * GIB)
    local = Workload("inference", 3 * GIB, inference=True, model="gemma3:12b")
    assert policy.decide(current, local).admitted
    decision = policy.decide(current, local, reserved_bytes=GIB)
    assert not decision.admitted and decision.reason == "WAITING_FOR_HOST_MEMORY"


def test_tool_admission_accounts_for_active_role_routed_model_budget(tmp_path):
    data = copy.deepcopy(profile().data)
    data["model_memory_bytes"] = {"gemma3:12b": 3 * GIB}
    measured = Profile(data)
    g = ResourceGuardian(measured, sampler=lambda _: replace(observation(), host_available_bytes=5 * GIB))
    queue = JobQueue(tmp_path / "jobs.db", guardian=g)
    # Admit using an observation with sufficient headroom; the subsequent tool
    # decision uses the tighter observation while the first job owns its slot.
    g.sampler = lambda _: observation()
    provider = Provider("ollama-deep", "local", "gemma3:12b", 4096, 0, 1)
    job = queue.submit(agent="a17", prompt="fixture", model_role="deep", priority="high", ram_mb=128)
    assert queue.claim_direct(job["id"], [provider])
    g.sampler = lambda _: replace(observation(), host_available_bytes=5 * GIB)
    from app.resource_guardian import active_queue_memory_bytes

    with queue.connect() as db:
        assert active_queue_memory_bytes(db, data["model_memory_bytes"]) == 3 * GIB
    result = run_guarded(
        g, queue.db_path, [sys.executable, "-c", "raise AssertionError('must not spawn')"],
        workload=Workload("tools", 128 * MIB), work_key="shared-reservation:fixture", timeout_seconds=2,
        output=subprocess.DEVNULL,
    )
    assert result["status"] == "DEFERRED"
    assert result["decision"]["reason"] == "WAITING_FOR_HOST_MEMORY"
    queue.finish(job["id"], result="fixture complete")
    with queue.connect() as db:
        assert active_queue_memory_bytes(db, data["model_memory_bytes"]) == 0


def test_resolved_reservation_survives_profile_change_and_restart(tmp_path):
    from app.resource_guardian import active_queue_reservations

    data = copy.deepcopy(profile().data)
    data["model_memory_bytes"] = {"gemma3:12b": 128 * MIB, "larger:fixture": 3 * GIB}
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "jobs.db"
    queue = JobQueue(path, guardian=g)
    provider = Provider("ollama-deep", "local", "gemma3:12b", 4096, 0, 1)
    job = queue.submit(agent="a17", prompt="fixture", model_role="deep", priority="high", ram_mb=64)
    claimed = queue.claim_direct(job["id"], [provider])
    assert claimed and claimed["attempts"] == 1
    with queue.connect() as db:
        reservations = active_queue_reservations(db, data["model_memory_bytes"])
        assert reservations == [{
            "job_id": job["id"], "attempt": 1, "model": "gemma3:12b",
            "memory_bytes": 128 * MIB, "admission_profile_sha256": g.profile.digest,
            "source": "ADMISSION_BOUND",
        }]
        assert active_queue_reservations(db, {"gemma3:12b": 64 * MIB})[0]["memory_bytes"] == 128 * MIB
        assert active_queue_reservations(db, {"gemma3:12b": 256 * MIB})[0]["memory_bytes"] == 256 * MIB
    restarted = JobQueue(path, guardian=g)
    with restarted.connect() as db:
        assert g.status(db)["active_queue_reservations"] == reservations
    restarted.finish(job["id"], result="fixture complete", expected_attempt=1)
    with restarted.connect() as db:
        assert active_queue_reservations(db, data["model_memory_bytes"]) == []
        assert db.execute("SELECT count(*) FROM compute_resource_job_reservations").fetchone()[0] == 1


def test_legacy_queue_reservation_uses_conservative_qualified_budget(tmp_path):
    from app.resource_guardian import active_queue_reservations

    g = guardian()
    queue = JobQueue(tmp_path / "jobs.db", guardian=g)
    provider = Provider("ollama-deep", "local", "gemma3:12b", 4096, 0, 1)
    job = queue.submit(agent="a17", prompt="fixture", model_role="deep", priority="high", ram_mb=128)
    assert queue.claim_direct(job["id"], [provider])
    with queue.connect() as db:
        db.execute("DELETE FROM compute_resource_job_reservations WHERE job_id=?", (job["id"],))
        rows = active_queue_reservations(db, {"gemma3:12b": 128 * MIB, "large:fixture": GIB})
        assert rows[0]["memory_bytes"] == GIB
        assert rows[0]["source"] == "LEGACY_CONSERVATIVE"


def test_offqueue_and_queue_share_one_guarded_inference_slot(tmp_path, monkeypatch):
    from app.resource_guardian import local_inference_permit
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "jobs.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    provider = Provider("ollama-deep", "local", "gemma3:12b", 4096, 0, 1)
    job = queue.submit(agent="a17", prompt="fixture", model=provider.model, priority="high", ram_mb=128)
    args = (provider.model, SETTINGS.ollama_base_url)
    with local_inference_permit(*args, context_tokens=4096) as (dispatch, complete):
        dispatch()
        assert queue.claim_direct(job["id"], [provider]) is None
        with pytest.raises(PermissionError):
            with local_inference_permit(*args, context_tokens=4096):
                pytest.fail("overlapping off-queue admission")
        complete()
    assert queue.claim_direct(job["id"], [provider])
    with pytest.raises(PermissionError):
        with local_inference_permit(*args, context_tokens=4096):
            pytest.fail("overlapping queue admission")
    queue.finish(job["id"], result="fixture")
    with pytest.raises(RuntimeError, match="fixture disconnect"):
        with local_inference_permit(*args, context_tokens=4096) as (dispatch, _):
            dispatch()
            raise RuntimeError("fixture disconnect")
    with queue.connect() as db:
        db.execute("UPDATE compute_resource_permits SET lease_until=0 WHERE lane='inference'")
        assert len(g.status(db)["active_inference_permits"]) == 1
    with pytest.raises(PermissionError):
        with local_inference_permit(*args, context_tokens=4096):
            pytest.fail("uncertain request still owns its slot")


def test_offqueue_guardian_does_not_create_an_independent_database(tmp_path, monkeypatch):
    from app.resource_guardian import local_inference_permit
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "missing.db"
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    with pytest.raises(PermissionError, match="ledger unavailable"):
        with local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096):
            pytest.fail("missing shared ledger must deny")
    assert not path.exists()

@pytest.mark.parametrize(
    "payload,accepted",
    [
        ({"response": "  verified fixture  ", "done": True}, True),
        ({"response": 123, "done": True}, False),
        ({"response": ["fixture"], "done": True}, False),
        ({"response": {"text": "fixture"}, "done": True}, False),
        ({"response": "fixture", "done": 1}, False),
        ({"response": "fixture", "done": False}, False),
        ({"response": "   ", "done": True}, False),
        (["fixture"], False),
    ],
)
def test_guarded_gateway_settles_only_valid_terminal_text(tmp_path, monkeypatch, payload, accepted):
    import app.model_gateway as module
    from app.compute_ledger import ComputeLedger
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "jobs.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    monkeypatch.setattr(module, "require_compute_capacity", lambda *args, **kwargs: None)
    monkeypatch.setattr(module, "generation_options", lambda: {})
    settings = replace(SETTINGS, fast_model="gemma3:12b", context_tokens=4096, max_output_tokens=512)
    gateway = module.ModelGateway(ledger=ComputeLedger(str(tmp_path / "ledger.db")), settings=settings)
    monkeypatch.setattr(gateway, "_post", lambda *args: payload)
    if accepted:
        assert gateway.local(prompt="fixture").text == "verified fixture"
    else:
        with pytest.raises(RuntimeError, match="invalid or incomplete response"):
            gateway.local(prompt="fixture")
    with queue.connect() as db:
        states = db.execute("SELECT state FROM compute_resource_permits WHERE lane='inference'").fetchall()
        assert [row[0] for row in states] == ["COMPLETED" if accepted else "RUNNING"]


def test_simultaneous_offqueue_admission_has_one_winner(tmp_path, monkeypatch):
    from app.resource_guardian import local_inference_permit
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "jobs.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    start = threading.Barrier(2)
    denied = threading.Event()

    def contender():
        start.wait(timeout=10)
        try:
            with local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096) as (dispatch, complete):
                dispatch()
                assert denied.wait(timeout=10), "competing admission did not deny"
                complete()
                return "admitted"
        except PermissionError as exc:
            assert "QUALIFIED_LANE_CAPACITY" in str(exc)
            denied.set()
            return "denied"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(contender) for _ in range(2)]
        assert sorted(future.result(timeout=20) for future in futures) == ["admitted", "denied"]
    with queue.connect() as db:
        assert not g.status(db)["active_inference_permits"]

def test_offqueue_process_crash_retains_permit(tmp_path, monkeypatch):
    from pathlib import Path
    from app.resource_guardian import local_inference_permit
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "jobs.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    ready = tmp_path / "admitted"
    crash = tmp_path / "crash"
    worker = """
import copy
import os
from pathlib import Path
import runpy
import sys
import time
from app.resource_guardian import Profile, ResourceGuardian, local_inference_permit
from app.settings import SETTINGS

fixture = runpy.run_path(sys.argv[1])
data = copy.deepcopy(fixture["profile"]().data)
data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
g = ResourceGuardian(Profile(data), sampler=lambda _: fixture["observation"]())
ResourceGuardian.from_environment = classmethod(lambda cls: g)
with local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096) as (dispatch, _):
    dispatch()
    Path(sys.argv[2]).touch()
    deadline = time.monotonic() + 30
    while not Path(sys.argv[3]).exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    os._exit(23)
"""
    test_path = Path(__file__).resolve()
    process = subprocess.Popen(
        [sys.executable, "-c", worker, str(test_path), str(ready), str(crash)],
        cwd=test_path.parents[1], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 15
        while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert ready.exists(), "isolated worker did not acquire permit"
        with pytest.raises(PermissionError, match="QUALIFIED_LANE_CAPACITY"):
            with local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096):
                pytest.fail("separate process already holds the inference slot")
        crash.touch()
        _, stderr = process.communicate(timeout=15)
        assert process.returncode == 23, stderr.decode(errors="replace")
        with queue.connect() as db:
            db.execute("UPDATE compute_resource_permits SET lease_until=0 WHERE lane='inference'")
        restarted = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
        with restarted.connect() as db:
            assert len(g.status(db)["active_inference_permits"]) == 1
        with pytest.raises(PermissionError, match="QUALIFIED_LANE_CAPACITY"):
            with local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096):
                pytest.fail("crashed requester does not establish backend termination")
    finally:
        if process.poll() is None:
            process.kill()
        process.communicate(timeout=10)


def test_offqueue_settlement_failure_preserves_reservation(tmp_path, monkeypatch):
    import sqlite3
    from app.resource_guardian import local_inference_permit
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "jobs.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
        db.execute("""CREATE TRIGGER fixture_settlement_failure
            BEFORE UPDATE OF state ON compute_resource_permits
            WHEN NEW.state='COMPLETED' BEGIN
                SELECT RAISE(ABORT, 'fixture settlement failure');
            END""")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    with pytest.raises(sqlite3.IntegrityError, match="fixture settlement failure"):
        with local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096) as (dispatch, complete):
            dispatch()
            complete()
    with queue.connect() as db:
        assert len(g.status(db)["active_inference_permits"]) == 1
        assert db.execute("SELECT state FROM compute_resource_permits").fetchone()[0] == "RUNNING"
    with pytest.raises(PermissionError, match="QUALIFIED_LANE_CAPACITY"):
        with local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096):
            pytest.fail("failed settlement must not release the reservation")



@pytest.mark.parametrize("payload,status,paused,expected", [
    ({"response": "Fixture [1]", "done": True}, 200, False, "COMPLETED"),
    ({"response": "Fixture [1]", "done": False}, 200, False, "RUNNING"),
    ({"response": 123, "done": True}, 200, False, "RUNNING"),
    ({"response": "Fixture [1]", "done": True}, 200, True, None),
    (b'{"response":"Fixture [1]","done":false,"done":true}', 200, False, "RUNNING"),
    (b'{"response":"Fixture [1]","done":true,"extra":NaN}', 200, False, "RUNNING"),
    ({"response": "Fixture [1]", "done": True}, 302, False, "RUNNING"),
])
def test_document_generation_uses_shared_inference_ledger(tmp_path, monkeypatch, payload, status, paused, expected):
    import io
    from app import local_knowledge, compute_profile
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "queue.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    if not paused:
        with queue.connect() as db:
            db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    monkeypatch.setattr(compute_profile, "require_compute_capacity", lambda *args, **kwargs: None)
    monkeypatch.setattr(local_knowledge, "GENERATION_MODEL", "gemma3:12b")
    monkeypatch.setattr(local_knowledge, "generation_base_url", lambda: SETTINGS.ollama_base_url)
    engine = local_knowledge.KnowledgeEngine(tmp_path / "knowledge")
    monkeypatch.setattr(engine, "retrieve", lambda *args: {"results": [
        {"citation": "[1]", "source": "fixture", "passage": "Synthetic evidence"}
    ]})
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(request.full_url)
            with queue.connect() as db:
                assert db.execute("SELECT state FROM compute_resource_permits").fetchone()[0] == "RUNNING"
            response = io.BytesIO(payload if isinstance(payload, bytes) else json.dumps(payload).encode())
            response.status = status
            return response

    def opener(*handlers):
        from app.settings import _NoRedirect

        assert handlers[0].proxies == {}
        assert isinstance(handlers[1], _NoRedirect)
        assert handlers[1].redirect_request(None, None, 302, "", {}, "https://example.invalid") is None
        return Opener()

    monkeypatch.setattr(local_knowledge.urllib.request, "build_opener", opener)
    if paused:
        with pytest.raises(PermissionError):
            engine.answer("fixture")
        assert not calls
    elif expected == "COMPLETED":
        assert engine.answer("fixture")["citations_valid"]
        assert len(calls) == 1
    else:
        with pytest.raises(RuntimeError, match="invalid or incomplete"):
            engine.answer("fixture")
        assert len(calls) == 1
    with queue.connect() as db:
        states = db.execute("SELECT state FROM compute_resource_permits").fetchall()
        assert [row[0] for row in states] == ([] if expected is None else [expected])


CPU_FIXTURE_IDENTITY = {"bundle_sha256": "b"*64, "runtime_versions": {
    name: "fixture" for name in ("onnxruntime", "transformers", "tokenizers", "numpy")
}}


def test_cpu_embedding_shares_inference_slot_and_denies_unqualified_runtime(tmp_path, monkeypatch):
    from app.resource_guardian import cpu_embedding_permit, local_inference_permit
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024,
                cpu_embedding={"model_sha256": "a"*64, "threads": 2, "memory_bytes": 128*MIB, **CPU_FIXTURE_IDENTITY})
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "queue.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    with pytest.raises(PermissionError, match="OWNER_BACKGROUND_PAUSED"):
        with cpu_embedding_permit("a"*64, 2, **CPU_FIXTURE_IDENTITY):
            pytest.fail("owner-paused CPU embedding admitted")
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    for digest, threads in (("b"*64,2), ("a"*64,3)):
        with pytest.raises(PermissionError, match="unqualified"):
            with cpu_embedding_permit(digest,threads,**CPU_FIXTURE_IDENTITY):
                pytest.fail("unqualified CPU embedding admitted")
    for identity in ({}, {**CPU_FIXTURE_IDENTITY, "bundle_sha256": "c"*64},
                     {**CPU_FIXTURE_IDENTITY, "runtime_versions": {}}):
        with pytest.raises(PermissionError, match="unqualified"):
            with cpu_embedding_permit("a"*64, 2, **identity):
                pytest.fail("unqualified bundle admitted")
    with cpu_embedding_permit("a"*64, 2, **CPU_FIXTURE_IDENTITY) as (dispatch, complete):
        dispatch()
        with queue.connect() as db:
            assert tuple(db.execute("SELECT lane,memory_bytes,cpu_threads FROM compute_resource_permits").fetchone()) == ("inference",128*MIB,2)
        with pytest.raises(PermissionError, match="QUALIFIED_LANE_CAPACITY"):
            with local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096):
                pytest.fail("overlapping Ollama admission")
        complete()
    with local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096) as (dispatch, complete):
        dispatch()
        with pytest.raises(PermissionError, match="QUALIFIED_LANE_CAPACITY"):
            with cpu_embedding_permit("a"*64,2,**CPU_FIXTURE_IDENTITY):
                pytest.fail("overlapping CPU admission")
        complete()
    with queue.connect() as db:
        assert not g.status(db)["active_inference_permits"]


def test_document_cpu_embedding_acquires_permit_before_encoder_load(tmp_path, monkeypatch):
    import numpy as np
    from app import local_knowledge, compute_profile

    data = copy.deepcopy(profile().data)
    data["cpu_embedding"] = {"model_sha256":"a"*64, "threads":2, "memory_bytes":128*MIB, **CPU_FIXTURE_IDENTITY}
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "queue.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setenv("ORQEVIA_MINILM_BACKEND", "onnx")
    monkeypatch.setenv("ORQEVIA_MINILM_ONNX_DIR", str(tmp_path))
    monkeypatch.setenv("ORQEVIA_MINILM_ONNX_SHA256", "a"*64)
    monkeypatch.setenv("ORQEVIA_MINILM_ONNX_THREADS", "2")
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    monkeypatch.setattr(compute_profile, "require_bounded_work_capacity", lambda: None)
    engine = local_knowledge.KnowledgeEngine(tmp_path / "knowledge")
    calls = []

    class Encoder:
        def encode(self, texts, **kwargs):
            return np.asarray([[1.,0.] for _ in texts])

    def load():
        calls.append(True)
        with queue.connect() as db:
            assert db.execute("SELECT state FROM compute_resource_permits").fetchone()[0] == "RUNNING"
        return Encoder()

    from app import onnx_embedding
    monkeypatch.setattr(onnx_embedding, "guarded_bundle_identity", lambda _: CPU_FIXTURE_IDENTITY)
    monkeypatch.setattr(engine, "_encoder", load)
    with pytest.raises(PermissionError, match="OWNER_BACKGROUND_PAUSED"):
        engine._embed(["fixture"])
    assert not calls
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    assert engine._embed(["fixture"]).shape == (1,2)
    assert calls == [True]
    with queue.connect() as db:
        assert not g.status(db)["active_inference_permits"]


@pytest.mark.parametrize("payload,expected", [
    ({"embedding":[1,2]}, "COMPLETED"),
    ({"embeddings":[[1,2]]}, "COMPLETED"),
    ({"embeddings":[[1,2],[3,4]]}, "RUNNING"),
    ({"embedding":[0,0]}, "RUNNING"),
    ({"embedding":[True,2]}, "RUNNING"),
])
def test_shared_embedding_route_and_ambiguous_settlement(tmp_path, monkeypatch, payload, expected):
    import io
    from app.direct_stream import offqueue_embedding
    from app.hybrid_memory import HybridMemory
    from app import compute_profile
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "queue.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    monkeypatch.setattr(compute_profile, "require_compute_capacity", lambda *args, **kwargs: None)
    settings = replace(SETTINGS, context_tokens=4096)
    calls = []

    def opener(request, timeout):
        calls.append(request.full_url)
        assert request.full_url == settings.ollama_base_url + "/api/embeddings"
        body = json.loads(request.data)
        assert body["prompt"] == "fixture" and "input" not in body
        with queue.connect() as db:
            assert db.execute("SELECT state FROM compute_resource_permits").fetchone()[0] == "RUNNING"
        return io.BytesIO(json.dumps(payload).encode())

    def invoke():
        return offqueue_embedding("fixture", "gemma3:12b", settings.ollama_base_url,
                                  settings=settings, timeout=15, opener=opener,
                                  validate=HybridMemory._validate_vector)

    with pytest.raises(PermissionError, match="OWNER_BACKGROUND_PAUSED"):
        invoke()
    assert not calls
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    if expected == "COMPLETED":
        assert invoke() == [1.,2.]
    else:
        with pytest.raises((ValueError, RuntimeError)):
            invoke()
    assert len(calls) == 1
    with queue.connect() as db:
        assert db.execute("SELECT state FROM compute_resource_permits").fetchone()[0] == expected


def test_undispatched_expiry_fences_delayed_executor(tmp_path, monkeypatch):
    from app.resource_guardian import local_inference_permit
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
    clock = [time.time()]
    g = ResourceGuardian(Profile(data), sampler=lambda _: replace(observation(), captured_at=clock[0]), clock=lambda: clock[0])
    path = tmp_path / "queue.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    args = ("gemma3:12b", SETTINGS.ollama_base_url)
    with local_inference_permit(*args, context_tokens=4096, timeout_seconds=1) as (old_dispatch, old_complete):
        clock[0] += 2
        with local_inference_permit(*args, context_tokens=4096) as (dispatch, complete):
            with pytest.raises(PermissionError, match="expired or already used"):
                old_dispatch()
            with pytest.raises(RuntimeError, match="settlement failed"):
                old_complete()
            dispatch()
            complete()
    with queue.connect() as db:
        states = {row[0] for row in db.execute("SELECT state FROM compute_resource_permits")}
        assert states == {"NOT_DISPATCHED", "COMPLETED"}


def test_undispatched_exception_and_new_owner_pause_release_only_reserved(tmp_path, monkeypatch):
    from app.resource_guardian import local_inference_permit
    from app.settings import SETTINGS

    data = copy.deepcopy(profile().data)
    data.update(qualified_context_tokens=8192, qualified_output_tokens=1024)
    g = ResourceGuardian(Profile(data), sampler=lambda _: observation())
    path = tmp_path / "queue.db"
    queue = JobQueue(path, QueuePolicy(coordinated=False), guardian=g)
    BackgroundAdmission(path).install_paused(actor="TEST", reason="Fixture")
    with queue.connect() as db:
        db.execute("UPDATE compute_background_admission SET paused=0,generation=1 WHERE id=1")
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", "fixture")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    monkeypatch.setattr(ResourceGuardian, "from_environment", classmethod(lambda cls: g))
    args = ("gemma3:12b", SETTINGS.ollama_base_url)
    with pytest.raises(ValueError, match="preparation failed"):
        with local_inference_permit(*args, context_tokens=4096):
            raise ValueError("preparation failed")
    with local_inference_permit(*args, context_tokens=4096) as (dispatch, _):
        with queue.connect() as db:
            db.execute("UPDATE compute_background_admission SET paused=1,generation=2 WHERE id=1")
        with pytest.raises(PermissionError, match="OWNER_BACKGROUND_PAUSED"):
            dispatch()
    with queue.connect() as db:
        assert [row[0] for row in db.execute("SELECT state FROM compute_resource_permits")] == ["NOT_DISPATCHED", "NOT_DISPATCHED"]
        assert not g.status(db)["active_inference_permits"]


@pytest.mark.parametrize("kind", ["missing", "invalid_json", "invalid_profile", "oversized"])
def test_configured_invalid_guardian_never_creates_unguarded_queue(tmp_path, monkeypatch, kind):
    from app.resource_guardian import local_inference_permit, cpu_embedding_permit
    from app.settings import SETTINGS

    configured = tmp_path / "profile.json"
    if kind == "invalid_json":
        configured.write_text("{", encoding="utf-8")
    elif kind == "invalid_profile":
        configured.write_text('{"schema":"invalid"}', encoding="utf-8")
    elif kind == "oversized":
        configured.write_bytes(b" " * 131073)
    path = tmp_path / "not-created" / "queue.db"
    monkeypatch.setenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", str(configured))
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    with pytest.raises(PermissionError, match="Configured resource guardian unavailable"):
        JobQueue(path, QueuePolicy(coordinated=False))
    with pytest.raises(PermissionError, match="Configured resource guardian unavailable"):
        with local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096):
            pytest.fail("invalid configured guardian admitted Ollama")
    with pytest.raises(PermissionError, match="Configured resource guardian unavailable"):
        with cpu_embedding_permit("a"*64, 2):
            pytest.fail("invalid configured guardian admitted CPU embedding")
    assert not path.parent.exists()


def test_unconfigured_guardian_retains_legacy_mode(tmp_path, monkeypatch):
    monkeypatch.delenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", raising=False)
    queue = JobQueue(tmp_path / "queue.db", QueuePolicy(coordinated=False))
    assert queue.guardian is None


def test_guarded_direct_launcher_has_no_duplicate_threads_or_memory_backlog(tmp_path, monkeypatch):
    from app import compute_queue_api as api

    queue = JobQueue(tmp_path / "launch.db", guardian=guardian())
    monkeypatch.setattr(api, "queue", queue)
    monkeypatch.setattr(api, "OUTPUT_QUEUE_MODE", "direct")
    monkeypatch.setattr(api, "_direct_stop", threading.Event())
    monkeypatch.setattr(api, "_direct_launch_active", False)
    entered, release, finished = threading.Event(), threading.Event(), threading.Event()
    calls = []
    original = api._run_guarded_direct
    monkeypatch.setattr(queue, "iter_dispatchable_ids", lambda: iter(["first"]))

    def run(job_id):
        calls.append(job_id)
        entered.set()
        assert release.wait(5)
        return True

    def wrapped():
        try:
            original()
        finally:
            finished.set()

    monkeypatch.setattr(api, "_run_direct", run)
    monkeypatch.setattr(api, "_run_guarded_direct", wrapped)
    try:
        api.dispatch("first")
        assert entered.wait(2)
        for index in range(500):
            api.dispatch("first" if index % 2 else str(index))
        assert calls == ["first"]
        assert api._direct_launch_active
    finally:
        release.set()
        assert finished.wait(5)
    assert not api._direct_launch_active and queue.wake.is_set()


def test_guarded_direct_denial_does_not_create_retry_spin(tmp_path, monkeypatch):
    from app import compute_queue_api as api

    queue = JobQueue(tmp_path / "denial.db", guardian=guardian())
    monkeypatch.setattr(api, "queue", queue)
    monkeypatch.setattr(api, "_direct_launch_active", True)
    monkeypatch.setattr(api, "_direct_stop", threading.Event())
    monkeypatch.setattr(queue, "iter_dispatchable_ids", lambda: iter(["denied"]))
    monkeypatch.setattr(api, "_run_direct", lambda _: False)
    queue.wake.clear()
    api._run_guarded_direct()
    assert not api._direct_launch_active
    assert not queue.wake.is_set()


def test_guarded_launcher_skips_blocked_head_and_pages_past_scan_limit(tmp_path, monkeypatch):
    from app import compute_queue_api as api

    queue = JobQueue(tmp_path / "priority.db", guardian=guardian())
    # Synthetic queued identities; no provider or external work.
    jobs = [queue.submit(agent="a17", prompt=f"fixture {i}", priority="high",
                         idempotency_key=f"fixture-{i}")["id"] for i in range(501)]
    assert list(queue.iter_dispatchable_ids()) == jobs
    monkeypatch.setattr(api, "queue", queue)
    monkeypatch.setattr(api, "_direct_stop", threading.Event())
    monkeypatch.setattr(api, "_direct_launch_active", True)
    calls = []

    def run(identifier):
        calls.append(identifier)
        return identifier == jobs[-1]

    monkeypatch.setattr(api, "_run_direct", run)
    queue.wake.clear()
    api._run_guarded_direct()
    assert calls == jobs
    assert queue.wake.is_set() and not api._direct_launch_active


@pytest.mark.parametrize("failure", [None, "start", "recover"])
def test_production_compute_lifecycle_has_one_owner_and_cleans_failed_start(monkeypatch, failure):
    import asyncio
    from app import direct_entry, production_entry
    from app.activity_pockets import api as pocket_api, worker as pocket_worker

    events = []

    def start():
        events.append("start")
        if failure == "start":
            raise RuntimeError("fixture startup failure")

    class Workflows:
        def recover_pending(self):
            events.append("recover")
            if failure == "recover":
                raise RuntimeError("fixture recovery failure")

    class Worker:
        def __init__(self, factory):
            pass

        def start(self):
            events.append("pocket_start")
            return self

        def stop(self):
            events.append("pocket_stop")

    def unexpected_start():
        pytest.fail("production wrapper redundantly started compute")

    monkeypatch.setattr(direct_entry, "start_compute_queue", start)
    monkeypatch.setattr(direct_entry, "get_project_workflow_service", Workflows)
    monkeypatch.setattr(direct_entry, "stop_compute_queue", lambda: events.append("stop"))
    monkeypatch.setattr(direct_entry, "close_ledgers", lambda: events.append("close"))
    monkeypatch.setattr(production_entry.compute_queue_api, "start_compute_queue", unexpected_start)
    monkeypatch.setattr(pocket_api, "default_factory", lambda: None)
    monkeypatch.setattr(pocket_worker, "Worker", Worker)

    async def exercise():
        async with production_entry._lifespan(production_entry.app):
            events.append("ready")

    if failure:
        with pytest.raises(RuntimeError, match="fixture"):
            asyncio.run(exercise())
        assert events == (["start", "stop", "close"] if failure == "start"
                          else ["start", "recover", "stop", "close"])
    else:
        asyncio.run(exercise())
        assert events == ["start", "recover", "pocket_start", "ready", "pocket_stop", "stop", "close"]


@pytest.mark.parametrize("denial", ["expired", "paused", "missing_owner_state"])
def test_guarded_queue_wire_fence_rechecks_current_authority(tmp_path, denial):
    queue = JobQueue(tmp_path / "wire.db", QueuePolicy(coordinated=False), guardian=guardian())
    admission = BackgroundAdmission(queue.db_path)
    state = admission.install_paused(actor="TEST", reason="Synthetic dispatch fixture")
    admission.set_paused(False, expected_generation=state["generation"], actor="TEST", reason="Synthetic admission")
    provider = Provider("ollama-deep", "local", "gemma3:12b", 4096, 0, 1)
    job = queue.submit(agent="a17", prompt="fixture", model_role="deep", priority="background", ram_mb=128)
    claimed = queue.claim_direct(job["id"], [provider])
    assert claimed and claimed["attempts"] == 1
    assert queue.enter_local_dispatch_protocol(job["id"], provider.name, expected_attempt=1)
    if denial == "paused":
        state = admission.state()
        admission.set_paused(True, expected_generation=state["generation"], actor="TEST", reason="Synthetic pause")
    else:
        with queue.connect() as db:
            if denial == "expired":
                db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time()-1, job["id"]))
            else:
                db.execute("DELETE FROM compute_background_admission WHERE id=1")
    receipt = {"route":"/api/chat","request_payload_sha256":"a"*64}
    assert not queue.record_local_request_dispatch(job["id"], provider.name, receipt, expected_attempt=1)
    with queue.connect() as db:
        assert db.execute("SELECT count(*) FROM compute_events WHERE job_id=? AND event_type='local_request_dispatched'", (job["id"],)).fetchone()[0] == 0
    queue.abort(job["id"], "fixture denied dispatch", expected_attempt=1)
    queue.settle_local(job["id"], expected_attempt=1)
    assert queue.get(job["id"])["local_inflight"] == 0


def test_guarded_owner_pause_does_not_revoke_interactive_or_dispatched_authority(tmp_path):
    queue = JobQueue(tmp_path / "wire.db", QueuePolicy(coordinated=False), guardian=guardian())
    admission = BackgroundAdmission(queue.db_path)
    admission.install_paused(actor="TEST", reason="Synthetic pause")
    provider = Provider("ollama-deep", "local", "gemma3:12b", 4096, 0, 1)
    job = queue.submit(agent="a17", prompt="fixture", model_role="deep", priority="high", ram_mb=128)
    assert queue.claim_direct(job["id"], [provider])
    assert queue.enter_local_dispatch_protocol(job["id"], provider.name, expected_attempt=1)
    receipt = {"route":"/api/chat","request_payload_sha256":"a"*64}
    assert queue.record_local_request_dispatch(job["id"], provider.name, receipt, expected_attempt=1)
    with queue.connect() as db:
        db.execute("UPDATE compute_jobs SET lease_until=? WHERE id=?", (time.time()-1, job["id"]))
    assert queue.recover_expired() == 1
    assert queue.get(job["id"])["local_inflight"] == 1
    assert queue.record_local_request_completion(job["id"], provider.name, receipt, expected_attempt=1)
    assert queue.recover_expired() == 1
    assert queue.get(job["id"])["local_inflight"] == 0


def test_shared_accounting_reads_active_queue_once_and_preserves_permit_budgets(tmp_path):
    from app.resource_guardian import shared_inference_accounting

    g = guardian()
    queue = JobQueue(tmp_path / "jobs.db", guardian=g)
    provider = Provider("ollama-deep", "local", "gemma3:12b", 4096, 0, 1)
    job = queue.submit(agent="a17", prompt="fixture", model_role="deep", priority="high", ram_mb=64)
    assert queue.claim_direct(job["id"], [provider])
    queue.submit(agent="a17", prompt="waiting fixture", model_role="deep", ram_mb=64)
    now = time.time()
    with queue.connect() as db:
        db.executemany(
            "INSERT INTO compute_resource_permits VALUES(?,?,?,?,?,?,?,?,?)",
            [
                ("fixture-inference", "inference", 32 * MIB, 1, None, None, "RESERVED", now + 60, now),
                ("fixture-tool", "tools", 16 * MIB, 1, None, None, "RUNNING", now + 60, now),
                ("fixture-ended", "build", GIB, 1, None, None, "COMPLETED", now, now),
            ],
        )
        statements = []
        db.set_trace_callback(statements.append)
        try:
            assert shared_inference_accounting(db, {"gemma3:12b": 64 * MIB}) == (2, 176 * MIB)
        finally:
            db.set_trace_callback(None)
        assert len([sql for sql in statements if "FROM compute_jobs" in sql]) == 1
        assert not any("sqlite_master" in sql for sql in statements)
        assert shared_inference_accounting(db, {"gemma3:12b": 256 * MIB}) == (2, 304 * MIB)
    queue.finish(job["id"], result="fixture complete")
    with queue.connect() as db:
        assert shared_inference_accounting(db, g.profile.data["model_memory_bytes"]) == (1, 48 * MIB)


def test_shared_accounting_missing_queue_schema_fails_closed():
    import sqlite3
    from contextlib import closing
    from app.resource_guardian import active_queue_reservations, shared_inference_accounting

    with closing(sqlite3.connect(":memory:")) as db:
        assert active_queue_reservations(db, {}) == []
        with pytest.raises(sqlite3.OperationalError, match="no such table"):
            shared_inference_accounting(db, {})


@pytest.mark.parametrize("kind", ["duplicate", "oversized"])
def test_guardian_identity_rejects_ambiguous_or_truncated_response(monkeypatch, kind):
    import io
    from app.compute_profile import MAX_IDENTITY_RESPONSE_BYTES
    from app.resource_guardian import capture_runtime_identity

    data = copy.deepcopy(profile().data)
    data.update(
        require_runtime_identity=True,
        qualified_runtime_version="measured",
        qualified_context_tokens=131072,
        qualified_output_tokens=32768,
        model_digests={"gemma3:12b": "a" * 64},
    )
    policy = Profile(data)
    version = b'{"version":"measured"}'
    if kind == "duplicate":
        payload = b'{"version":"wrong","version":"measured"}'
    else:
        payload = version.ljust(MAX_IDENTITY_RESPONSE_BYTES, b' ') + b'x'
    calls = []

    def response(url, timeout):
        calls.append(url)
        return io.BytesIO(payload)

    from types import SimpleNamespace

    def open_response(request, timeout):
        result = response(request.full_url, timeout)
        result.status = 200
        return result

    monkeypatch.setattr("urllib.request.build_opener", lambda *handlers: SimpleNamespace(open=open_response))
    assert capture_runtime_identity(policy) is False
    assert len(calls) == 1 and calls[0].endswith("/api/version")


def test_unconfigured_worker_cannot_downgrade_installed_guardian(tmp_path, monkeypatch):
    monkeypatch.delenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", raising=False)
    path = tmp_path / "jobs.db"
    # A previously started worker shares exactly the same existing database.
    legacy = JobQueue(path, QueuePolicy(coordinated=False))
    provider = Provider("ollama-deep", "local", "gemma3:12b", 4096, 0, 1)
    first = legacy.submit(agent="a17", prompt="fixture", model_role="deep", priority="high", ram_mb=128)
    assert legacy.claim_direct(first["id"], [provider])
    second = legacy.submit(agent="a17", prompt="next", model_role="deep", priority="high", ram_mb=128)
    guarded = JobQueue(path, QueuePolicy(coordinated=False), guardian=guardian())
    for worker in (legacy, JobQueue(path, QueuePolicy(coordinated=False))):
        with pytest.raises(PermissionError, match="Installed resource guardian"):
            worker.claim_direct(second["id"], [provider])
        with pytest.raises(PermissionError, match="Installed resource guardian"):
            worker.claim("fixture", [provider])
        with pytest.raises(PermissionError, match="Installed resource guardian"):
            worker.record_local_request_dispatch(first["id"], provider.name,
                {"route": "/api/chat", "request_payload_sha256": "a"*64}, expected_attempt=1)
        assert worker.metrics()["resource_guardian"]["admission"] == "INSTALLED_GUARDIAN_CONFIGURATION_REQUIRED"
    assert guarded.get(second["id"])["status"] == "queued"
    assert guarded.get(first["id"])["status"] == "running"
    # Recovery/observation remain available; refusal is only at new admission.
    with guarded.connect() as db:
        assert db.execute("SELECT count(*) FROM compute_events WHERE event_type='local_request_dispatched'").fetchone()[0] == 0


@pytest.mark.parametrize("kind", ["ollama", "cpu"])
def test_unconfigured_offqueue_rechecks_shared_coordinator_before_wire(tmp_path, monkeypatch, kind):
    from app.resource_guardian import local_inference_permit, cpu_embedding_permit
    from app.settings import SETTINGS

    monkeypatch.delenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", raising=False)
    path = tmp_path / "jobs.db"
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    permit = (lambda: local_inference_permit("gemma3:12b", SETTINGS.ollama_base_url, context_tokens=4096)
              ) if kind == "ollama" else (lambda: cpu_embedding_permit("a"*64, 2))
    # Standalone use must not manufacture a coordinator or a pause record.
    with permit() as (dispatch, complete):
        dispatch()
        complete()
    assert not path.exists()

    queue = JobQueue(path, QueuePolicy(coordinated=False))
    with permit() as (dispatch, _):
        BackgroundAdmission(path).install_paused(actor="TEST", reason="Synthetic pause")
        with pytest.raises(PermissionError, match="OWNER_BACKGROUND_PAUSED"):
            dispatch()
    with pytest.raises(PermissionError, match="OWNER_BACKGROUND_PAUSED"):
        with permit():
            pytest.fail("paused ledger admitted unclassified inference")
    # Explicit authorized fixture resume is not implicit legacy initialization.
    state = BackgroundAdmission(path).state()
    BackgroundAdmission(path).set_paused(False, expected_generation=state["generation"], actor="TEST", reason="Fixture only")
    with permit() as (dispatch, _):
        JobQueue(path, QueuePolicy(coordinated=False), guardian=guardian())
        with pytest.raises(PermissionError, match="Installed resource guardian"):
            dispatch()
    with pytest.raises(PermissionError, match="Installed resource guardian"):
        with permit():
            pytest.fail("installed guardian downgraded")
    assert queue.metrics()["resource_guardian"]["admission"] == "INSTALLED_GUARDIAN_CONFIGURATION_REQUIRED"


def test_unconfigured_offqueue_does_not_ignore_unreadable_shared_ledger(tmp_path, monkeypatch):
    from app.resource_guardian import cpu_embedding_permit
    monkeypatch.delenv("ORQEVIA_RESOURCE_GUARDIAN_PROFILE", raising=False)
    path = tmp_path / "jobs.db"
    path.write_bytes(b"not a SQLite database")
    monkeypatch.setenv("ORQEVIA_COMPUTE_QUEUE_DB", str(path))
    with pytest.raises(PermissionError, match="ledger unavailable"):
        with cpu_embedding_permit("a"*64, 2):
            pytest.fail("unreadable shared ledger admitted inference")
    assert path.read_bytes() == b"not a SQLite database"


def test_reservation_only_projection_distinguishes_empty_legacy_and_retained_ownership(tmp_path):
    from app.resource_guardian import durable_guardian_required
    queue = JobQueue(tmp_path / "jobs.db", QueuePolicy(coordinated=False))
    with queue.connect() as db:
        db.execute("CREATE TABLE compute_resource_job_reservations (job_id TEXT)")
        assert durable_guardian_required(db) is False
        db.execute("INSERT INTO compute_resource_job_reservations VALUES ('retained-owner')")
        assert durable_guardian_required(db) is True
