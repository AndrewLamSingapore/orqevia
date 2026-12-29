"""Paired hybrid memory source benchmark: disposable SQL and stub embeddings only."""

import argparse
import hashlib
import importlib.util
import json
import platform
import sqlite3
import statistics
import tempfile
import time
import tracemalloc
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from app.memory import MemoryStore

COUNT = 800
VECTOR = [1.0, 0.5] * 32
QUERY = "rareterm"
CASES = ("current", "sparse", "stale", "unavailable")


def load(path, name):
    spec = importlib.util.spec_from_file_location(f"app.{name}", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load source")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.HybridMemory


def fixture(cls, path, case):
    store = MemoryStore(str(path))
    memory = cls(store, SimpleNamespace(ollama_base_url="http://unused.invalid", embedding_model="fixture"))
    rows = []
    vectors = []
    for i in range(COUNT):
        key = f"item-{i:04d}"
        value = {"summary": "rareterm" if i % 79 == 0 else "ordinary", "payload": "synthetic café " * 32}
        timestamp = f"2026-12-01T00:{i // 60:02d}:{i % 60:02d}+00:00"
        rows.append(("semantic", key, json.dumps(value, sort_keys=True), 0.8, timestamp))
        if case == "current" or case == "stale" or (case == "sparse" and i % 100 == 0):
            digest = memory._hash(memory._text({"memory_kind": "semantic", "memory_key": key, "value": value}))
            vectors.append(
                (
                    "semantic",
                    key,
                    "fixture",
                    "stale" if case == "stale" else digest,
                    json.dumps(VECTOR),
                    len(VECTOR),
                    timestamp,
                )
            )
    with closing(store.connect()) as db, db:
        db.executemany(
            "INSERT INTO durable_memory(memory_kind,memory_key,value_json,confidence,updated_at) VALUES(?,?,?,?,?)",
            rows,
        )
        db.executemany("INSERT INTO memory_embeddings VALUES(?,?,?,?,?,?,?)", vectors)
    return memory


def invoke(memory):
    calls = []

    def embed(text):
        calls.append("query" if text == QUERY else "repair")
        if text != QUERY:
            raise PermissionError("fixture unavailable repair")
        return VECTOR

    memory._embed = embed
    results = memory.search(QUERY, limit=10)
    return {"results": results, "status": memory.last_status, "calls": calls}


def compare(memories, case):
    expected = invoke(memories[0])
    if invoke(memories[1]) != expected:
        raise AssertionError("Hybrid output/status/inference parity failed")
    rows = [{"cpu_ns": [], "wall_ns": []} for _ in memories]
    for i in range(6):
        for side in range(2) if i % 2 == 0 else reversed(range(2)):
            cpu, wall = time.process_time_ns(), time.perf_counter_ns()
            observed = invoke(memories[side])
            rows[side]["cpu_ns"].append(time.process_time_ns() - cpu)
            rows[side]["wall_ns"].append(time.perf_counter_ns() - wall)
            if observed != expected:
                raise AssertionError("Timed retrieval parity failed")
    for memory, row in zip(memories, rows, strict=True):
        tracemalloc.start()
        try:
            observed = invoke(memory)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        if observed != expected:
            raise AssertionError("Allocation retrieval parity failed")
        original = memory._hash
        original_validate = memory._validate_vector
        calls = []
        validations = []

        def counted(text):
            calls.append(1)
            return original(text)

        def counted_validation(value):
            validations.append(1)
            return original_validate(value)

        memory._hash = counted
        memory._validate_vector = counted_validation
        try:
            if invoke(memory) != expected:
                raise AssertionError("Counted retrieval parity failed")
        finally:
            memory._hash = original
            memory._validate_vector = original_validate
        row["hash_calls"] = len(calls)
        row["validation_calls"] = len(validations)
        row["peak_python_bytes"] = peak
        row["median_cpu_ms"] = statistics.median(row["cpu_ns"]) / 1e6
        row["median_wall_ms"] = statistics.median(row["wall_ns"]) / 1e6
    return {
        "case": case,
        "before": rows[0],
        "after": rows[1],
        "stub_calls": expected["calls"],
        "output_sha256": hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", required=True, type=Path)
    parser.add_argument("--after", required=True, type=Path)
    args = parser.parse_args()
    sources = [args.before.resolve(), args.after.resolve()]
    classes = [load(path, f"_benchmark_hybrid_{i}") for i, path in enumerate(sources)]
    results = []
    with tempfile.TemporaryDirectory(prefix="hybrid-memory-fixture-") as directory:
        for case in CASES:
            memories = [fixture(cls, Path(directory) / f"{case}-{i}.db", case) for i, cls in enumerate(classes)]
            results.append(compare(memories, case))
    print(
        json.dumps(
            {
                "scope": "synthetic SQL hybrid search; stub embeddings; traced allocations not RSS",
                "records": COUNT,
                "dimensions": len(VECTOR),
                "repetitions": 6,
                "source_sha256": [hashlib.sha256(path.read_bytes()).hexdigest() for path in sources],
                "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "platform": platform.platform(),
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
