"""Compare actual lexical memory retrieval revisions on one disposable store."""

import argparse
import hashlib
import json
import platform
import runpy
import sqlite3
import statistics
import tempfile
import time
import tracemalloc
from contextlib import closing
from pathlib import Path

CASES = (
    ("dense", "fixture evidence", None, 1),
    ("dense", "fixture evidence", None, 10),
    ("dense", "fixture evidence", None, 50),
    ("filtered", "fixture evidence", {"semantic"}, 10),
    ("sparse", "rareterm", None, 10),
    ("empty", "absentterm", None, 10),
)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def seed(store):
    rows = []
    for index in range(520):
        value = {
            "summary": "fixture evidence " + ("rareterm " if index % 79 == 0 else ""),
            "payload": "synthetic unicode café 東京 " * 64,
            "nested": {"index": index, "enabled": True},
        }
        rows.append(
            (
                "semantic" if index % 2 else "project",
                f"fixture-{index:04d}",
                json.dumps(value, sort_keys=True),
                (index % 4) / 4,
                f"2026-12-01T00:{index // 60:02d}:{index % 5:02d}+00:00",
            )
        )
    with closing(store.connect()) as db, db:
        db.executemany(
            "INSERT INTO durable_memory(memory_kind,memory_key,value_json,confidence,updated_at) VALUES(?,?,?,?,?)",
            rows,
        )


def compare(stores, case):
    name, query, kinds, limit = case
    expected = stores[0].search(query, kinds=kinds, limit=limit)
    if stores[1].search(query, kinds=kinds, limit=limit) != expected:
        raise RuntimeError("Retrieval parity failed")
    measurements = [{"cpu_ns": [], "wall_ns": []} for _ in stores]
    for index in range(6):
        for side in (range(2) if index % 2 == 0 else reversed(range(2))):
            cpu, wall = time.process_time_ns(), time.perf_counter_ns()
            observed = stores[side].search(query, kinds=kinds, limit=limit)
            measurements[side]["cpu_ns"].append(time.process_time_ns() - cpu)
            measurements[side]["wall_ns"].append(time.perf_counter_ns() - wall)
            if observed != expected:
                raise RuntimeError("Timed retrieval parity failed")
    for store, result in zip(stores, measurements, strict=True):
        tracemalloc.start()
        try:
            observed = store.search(query, kinds=kinds, limit=limit)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        if observed != expected:
            raise RuntimeError("Traced retrieval parity failed")
        result["peak_python_bytes"] = peak
        result["median_cpu_ms"] = statistics.median(result["cpu_ns"]) / 1e6
        result["median_wall_ms"] = statistics.median(result["wall_ns"]) / 1e6
    return {
        "case": name,
        "limit": limit,
        "returned": len(expected),
        "output_sha256": digest(expected),
        "before": measurements[0],
        "after": measurements[1],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    args = parser.parse_args()
    sources = [args.before.resolve(), args.after.resolve()]
    classes = [runpy.run_path(str(path))["MemoryStore"] for path in sources]
    with tempfile.TemporaryDirectory(prefix="memory-search-fixture-") as folder:
        stores = [cls(str(Path(folder) / "memory.db")) for cls in classes]
        seed(stores[0])
        results = [compare(stores, case) for case in CASES]
    print(
        json.dumps(
            {
                "scope": "synthetic lexical retrieval; Python allocation peak, not process RSS",
                "source_sha256": [hashlib.sha256(path.read_bytes()).hexdigest() for path in sources],
                "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "platform": platform.platform(),
                "records": 520,
                "repetitions": 6,
                "results": results,
                "production_verified": False,
            },
            sort_keys=True,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
