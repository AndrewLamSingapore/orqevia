"""Paired context-pack byte-budget benchmark on actual source revisions."""

import argparse
import hashlib
import importlib.util
import json
import platform
import statistics
import sys
import time
import tracemalloc
from pathlib import Path

CASES = ((16, 100_000), (100, 500_000), (400, 2_000_000), (400, 32_000))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load context pack source")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def fixture(module, count, budget):
    candidates = [
        module.ContextCandidate(
            source_id=f"source-{i:04d}",
            provenance=f"fixture:{i}",
            content=f"{i}: " + ('café 🦀 "quoted" \\ slash\n' * (1 + i % 8)),
            observed_at=990.0,
            max_age_seconds=60.0,
            agent_ids=("a17",),
            task_tags=("coding",),
            priority=i % 5,
        )
        for i in range(count)
    ]
    return {
        "task_id": "benchmark-context",
        "agent_id": "a17",
        "task_tags": ("coding",),
        "constraints": ("Do not deploy.",),
        "candidates": candidates,
        "now": 1000.0,
        "max_bytes": budget,
    }


def compare(modules, count, budget):
    args = [fixture(module, count, budget) for module in modules]
    expected = modules[0].build_context_pack(**args[0])
    encoded = json.dumps(expected, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if len(encoded) > budget or modules[1].build_context_pack(**args[1]) != expected:
        raise RuntimeError("Context pack parity or budget failed")
    measurements = [{"cpu_ns": [], "wall_ns": []} for _ in modules]
    for repeat in range(6):
        for side in range(2) if repeat % 2 == 0 else reversed(range(2)):
            cpu, wall = time.process_time_ns(), time.perf_counter_ns()
            result = modules[side].build_context_pack(**args[side])
            measurements[side]["cpu_ns"].append(time.process_time_ns() - cpu)
            measurements[side]["wall_ns"].append(time.perf_counter_ns() - wall)
            if result != expected:
                raise RuntimeError("Timed context parity failed")
    for module, kwargs, row in zip(modules, args, measurements, strict=True):
        tracemalloc.start()
        try:
            result = module.build_context_pack(**kwargs)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        if result != expected:
            raise RuntimeError("Traced context parity failed")
        original = module._encoded_size
        calls = []

        def counted(value):
            calls.append(len(value["context"]) if "context" in value else 1)
            return original(value)

        module._encoded_size = counted
        try:
            if module.build_context_pack(**kwargs) != expected:
                raise RuntimeError("Instrumented context parity failed")
        finally:
            module._encoded_size = original
        row["record_serializations"] = sum(calls)
        row["peak_python_bytes"] = peak
        row["median_cpu_ms"] = statistics.median(row["cpu_ns"]) / 1e6
        row["median_wall_ms"] = statistics.median(row["wall_ns"]) / 1e6
    return {
        "candidates": count,
        "budget_bytes": budget,
        "selected": len(expected["context"]),
        "actual_bytes": len(encoded),
        "output_sha256": hashlib.sha256(encoded).hexdigest(),
        "before": measurements[0],
        "after": measurements[1],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", required=True, type=Path)
    parser.add_argument("--after", required=True, type=Path)
    args = parser.parse_args()
    sources = [args.before.resolve(), args.after.resolve()]
    modules = [load(path, f"_context_benchmark_{i}") for i, path in enumerate(sources)]
    results = [compare(modules, count, budget) for count, budget in CASES]
    print(
        json.dumps(
            {
                "scope": "synthetic context packing; traced Python allocations not RSS",
                "source_sha256": [hashlib.sha256(path.read_bytes()).hexdigest() for path in sources],
                "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "python": platform.python_version(),
                "platform": platform.platform(),
                "repetitions": 6,
                "real_model_calls": 0,
                "production_verified": False,
                "results": results,
            },
            sort_keys=True,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
