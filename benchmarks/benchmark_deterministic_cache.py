"""Measure the existing deterministic cache against stateless exact execution."""

import hashlib
import json
import platform
import statistics
import sys
import time
import tracemalloc
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app import deterministic_ops as ops

OPERATIONS = 256
CAPACITY = 128


def fixtures():
    small = json.dumps({"label": "fixture", "values": list(range(32))})
    large = json.dumps({"values": list(range(1024))})
    return (
        ("sha256_hot", 1, [("sha256", b"x" * 65536)] * OPERATIONS),
        ("json_format_hot", 1, [("json_format", small)] * OPERATIONS),
        ("json_validate_hot", 1, [("json_validate", large)] * OPERATIONS),
        ("json_format_oversize", 1, [("json_format", large)] * OPERATIONS),
        ("json_format_churn", 1, [("json_format", json.dumps({"i": i % 160})) for i in range(OPERATIONS)]),
        ("json_format_concurrent_hot", 4, [("json_format", small)] * OPERATIONS),
        ("json_format_concurrent_unique", 4, [("json_format", json.dumps({"i": i})) for i in range(OPERATIONS)]),
    )


def trial(requests, workers, cached, trace=False):
    cache = ops.DeterministicOps(source_version="synthetic", max_entries=CAPACITY) if cached else None
    execute = cache.execute if cache is not None else ops.execute_native

    def invoke(request):
        return execute(*request)

    if trace:
        tracemalloc.start()
    try:
        cpu, wall = time.process_time_ns(), time.perf_counter_ns()
        if workers == 1:
            outputs = [invoke(request) for request in requests]
        else:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                outputs = list(pool.map(invoke, requests))
        cpu_ns, wall_ns = time.process_time_ns() - cpu, time.perf_counter_ns() - wall
        peak = tracemalloc.get_traced_memory()[1] if trace else None
    finally:
        if trace:
            tracemalloc.stop()
    metrics = dict(cache.metrics) if cache is not None else None
    entries = len(cache._cache) if cache is not None else 0
    retained = sum(sys.getsizeof(value) for value in cache._cache.values()) if cache is not None else 0
    if cache is not None:
        if metrics["operations"] != len(requests) or metrics["hits"] + metrics["misses"] != len(requests):
            raise RuntimeError("Cache accounting mismatch")
        if metrics["model_calls"] != 0 or entries > CAPACITY or retained > CAPACITY * cache.MAX_CACHED_RESULT_BYTES:
            raise RuntimeError("Cache bounds or inference contract violated")
    return outputs, {
        "cpu_ns": cpu_ns,
        "wall_ns": wall_ns,
        "peak_python_bytes": peak,
        "cache_metrics": metrics,
        "retained_result_bytes": retained,
        "retained_entries": entries,
    }


def compare(name, workers, requests):
    expected = [ops.execute_native(*request) for request in requests]
    rows = [[], []]
    for i in range(6):
        for side in range(2) if i % 2 == 0 else reversed(range(2)):
            result, evidence = trial(requests, workers, cached=bool(side))
            if result != expected:
                raise RuntimeError("Exact execution parity failed")
            rows[side].append(evidence)
    summaries = []
    for side, samples in enumerate(rows):
        result, traced = trial(requests, workers, cached=bool(side), trace=True)
        if result != expected:
            raise RuntimeError("Traced output parity failed")
        summaries.append(
            {
                "trials": samples,
                "median_cpu_ms": statistics.median(row["cpu_ns"] for row in samples) / 1e6,
                "median_wall_ms": statistics.median(row["wall_ns"] for row in samples) / 1e6,
                "peak_python_bytes": traced["peak_python_bytes"],
                "retained_entries": traced["retained_entries"],
                "retained_result_bytes": traced["retained_result_bytes"],
                "cache_metrics": traced["cache_metrics"],
            }
        )
    return {
        "case": name,
        "workers": workers,
        "operations": len(requests),
        "output_sha256": hashlib.sha256(json.dumps(expected, ensure_ascii=False).encode()).hexdigest(),
        "stateless": summaries[0],
        "cached": summaries[1],
    }


def main():
    print(
        json.dumps(
            {
                "scope": "synthetic exact operations; fresh cache each trial; allocation tracing is not RSS",
                "source_sha256": hashlib.sha256(Path(ops.__file__).read_bytes()).hexdigest(),
                "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "python": platform.python_version(),
                "platform": platform.platform(),
                "capacity": CAPACITY,
                "repetitions": 6,
                "real_model_calls": 0,
                "production_verified": False,
                "results": [compare(*case) for case in fixtures()],
            },
            sort_keys=True,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
