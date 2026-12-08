"""Bounded synthetic contention benchmark of the existing provider circuit."""

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor

from app.provider_circuit import CircuitRejected, ProviderCircuits

ATTEMPTS = 100
LIMIT = 16
WORKERS = 16


def run():
    now = [100.0]
    circuits = ProviderCircuits(
        clock=lambda: now[0], failure_threshold=3, cooldown_seconds=30, max_inflight_per_provider=LIMIT
    )

    def attempt(_index):
        started = time.perf_counter_ns()
        try:
            permit = circuits.acquire("synthetic-provider")
            result = ("admitted", permit)
        except CircuitRejected as exc:
            if exc.code != "CIRCUIT_INFLIGHT_LIMIT":
                raise
            result = ("limited", None)
        return (*result, (time.perf_counter_ns() - started) / 1_000_000)

    # Hold every admitted permit until all contenders finish. This is bounded
    # admission contention, not a benchmark of network or inference latency.
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = list(pool.map(attempt, range(ATTEMPTS)))
    elapsed = time.perf_counter() - start
    permits = [permit for status, permit, _ in results if status == "admitted"]
    limited = sum(status == "limited" for status, _, _ in results)
    peak = circuits.snapshot("synthetic-provider")["active_permits"]
    if (len(permits), limited, peak) != (LIMIT, ATTEMPTS - LIMIT, LIMIT):
        raise RuntimeError("Admission limit qualification failed")
    for permit in permits:
        circuits.succeed(permit)
    if circuits.snapshot("synthetic-provider")["active_permits"] != 0:
        raise RuntimeError("Permit cleanup failed")

    for _ in range(3):
        circuits.fail(circuits.acquire("synthetic-provider"), "PROVIDER_TIMEOUT")
    try:
        circuits.acquire("synthetic-provider")
    except CircuitRejected as exc:
        if exc.code != "PROVIDER_CIRCUIT_OPEN":
            raise
    else:
        raise RuntimeError("Open circuit admitted work")

    now[0] += 30
    probe = circuits.acquire("synthetic-provider")
    if not probe.recovery_probe:
        raise RuntimeError("Expected half-open recovery probe")
    try:
        circuits.acquire("synthetic-provider")
    except CircuitRejected as exc:
        if exc.code != "PROVIDER_CIRCUIT_OPEN":
            raise
    else:
        raise RuntimeError("Half-open circuit admitted a second probe")
    circuits.succeed(probe)
    state = circuits.snapshot("synthetic-provider")
    if state["circuit_state"] != "CLOSED" or state["active_permits"] != 0:
        raise RuntimeError("Circuit recovery failed")

    samples = sorted(ms for _, _, ms in results)
    return {
        "status": "PASS",
        "scope": "SYNTHETIC_PROCESS_LOCAL_ADMISSION_ONLY",
        "attempts": ATTEMPTS,
        "worker_threads": WORKERS,
        "admitted": len(permits),
        "limited": limited,
        "peak_active_permits": peak,
        "admission_p95_ms": round(samples[math.ceil(0.95 * len(samples)) - 1], 6),
        "batch_elapsed_ms": round(elapsed * 1000, 3),
        "circuit_recovery": "PASS",
        "external_requests": 0,
        "production_slo_verified": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
