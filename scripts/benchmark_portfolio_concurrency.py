"""Bounded concurrent ingestion baseline on disposable SQLite databases."""

import json
import os
import platform
import sqlite3
import statistics
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import permutations
from pathlib import Path

from app.event_fabric import EventFabric
from scripts.benchmark_portfolio_fabric import event, summarize

UNIQUE = 40
WORKERS = (1, 2, 4)


def trial(workers):
    with tempfile.TemporaryDirectory(prefix="portfolio-concurrency-") as directory:
        fabric = EventFabric(str(Path(directory) / "events.db"))
        values = [event(index) for index in range(UNIQUE) for _ in range(2)]

        def ingest(value):
            started = time.perf_counter_ns()
            receipt = fabric.ingest(value)
            elapsed = time.perf_counter_ns() - started
            if receipt["event_id"] != value["event_id"] or not receipt["projected"]:
                raise AssertionError("Incomplete or mismatched concurrent receipt")
            return elapsed, receipt["inserted"]

        cpu_started = time.process_time_ns()
        started = time.perf_counter_ns()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(ingest, values))
        elapsed = (time.perf_counter_ns() - started) / 1e9
        cpu_ns = time.process_time_ns() - cpu_started
        if sum(inserted for _, inserted in results) != UNIQUE:
            raise AssertionError("Concurrent inbox deduplication failed")
        if fabric.recover_pending()["attempted"]:
            raise AssertionError("Incomplete projections remain")
        expected_ids = {value["event_id"] for value in values}
        with closing(fabric.connect()) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert {row[0] for row in db.execute("SELECT event_id FROM portfolio_events")} == expected_ids
            assert db.execute("SELECT count(*) FROM event_projections").fetchone()[0] == UNIQUE * 4
            assert (
                db.execute("SELECT count(*) FROM event_projections WHERE status='projected'").fetchone()[0]
                == UNIQUE * 4
            )
            assert db.execute("SELECT count(*) FROM semantic_graph_nodes").fetchone()[0] == UNIQUE
            assert db.execute("SELECT count(*) FROM event_evaluations").fetchone()[0] == UNIQUE
        with closing(fabric.memory.connect()) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            episodes = [
                json.loads(row[0])["event_id"] for row in db.execute("SELECT content_json FROM episodic_memory")
            ]
            assert len(episodes) == UNIQUE and set(episodes) == expected_ids
            assert db.execute("SELECT count(*) FROM durable_memory").fetchone()[0] == 0
        return {
            "workers": workers,
            "latency": summarize([duration for duration, _ in results]),
            "deliveries_per_second": round(len(results) / elapsed, 3),
            "cpu_ms_per_delivery": round(cpu_ns / len(results) / 1e6, 6),
            "wall_seconds": elapsed,
            "database_bytes": sum(p.stat().st_size for p in Path(directory).glob("*.db*")),
            "unique_events": UNIQUE,
            "projections": UNIQUE * 4,
            "memory_episodes": UNIQUE,
        }


def benchmark():
    # Each worker count occupies each run position twice. Every trial has a fresh database.
    orders = list(permutations(WORKERS))
    trials = []
    for repetition, order in enumerate(orders, start=1):
        for workers in order:
            trials.append({"repetition": repetition, **trial(workers)})
    summary = []
    for workers in WORKERS:
        rows = [row for row in trials if row["workers"] == workers]
        summary.append(
            {
                "workers": workers,
                "repetitions": len(rows),
                "median_deliveries_per_second": statistics.median(row["deliveries_per_second"] for row in rows),
                "median_trial_p95_ms": statistics.median(row["latency"]["p95_ms"] for row in rows),
                "worst_trial_p95_ms": max(row["latency"]["p95_ms"] for row in rows),
                "median_cpu_ms_per_delivery": statistics.median(row["cpu_ms_per_delivery"] for row in rows),
                "median_database_bytes": statistics.median(row["database_bytes"] for row in rows),
            }
        )
    return {
        "scope": "synthetic threaded SQLite baseline; not live distributed throughput",
        "source_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, cwd=Path(__file__).resolve().parents[1]
        ).strip(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "platform": platform.platform(),
        "logical_cpus": os.cpu_count(),
        "latency_scope": "ingest service time, excluding executor queue wait",
        "cpu_scope": "process CPU including executor setup and teardown, excluding integrity checks",
        "storage_scope": "database and matching sidecar bytes after integrity checks",
        "trial_order": orders,
        "summary": summary,
        "trials": trials,
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), sort_keys=True, allow_nan=False))
