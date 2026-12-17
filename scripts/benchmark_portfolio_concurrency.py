"""Bounded concurrent ingestion baseline on disposable SQLite databases."""

import argparse
import json
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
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

        def ingest(value, submitted):
            started = time.perf_counter_ns()
            receipt = fabric.ingest(value)
            elapsed = time.perf_counter_ns() - started
            if receipt["event_id"] != value["event_id"] or not receipt["projected"]:
                raise AssertionError("Incomplete or mismatched concurrent receipt")
            return elapsed, receipt["inserted"], started - submitted, time.perf_counter_ns() - submitted

        cpu_started = time.process_time_ns()
        started = time.perf_counter_ns()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(ingest, value, time.perf_counter_ns()) for value in values]
            results = [future.result() for future in futures]
        elapsed = (time.perf_counter_ns() - started) / 1e9
        cpu_ns = time.process_time_ns() - cpu_started
        if sum(inserted for _, inserted, _, _ in results) != UNIQUE:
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
            "latency": summarize([duration for duration, _, _, _ in results]),
            "queue_wait": summarize([wait for _, _, wait, _ in results]),
            "submission_to_receipt_latency": summarize([total for _, _, _, total in results]),
            "deliveries_per_second": round(len(results) / elapsed, 3),
            "cpu_ms_per_delivery": round(cpu_ns / len(results) / 1e6, 6),
            "wall_seconds": elapsed,
            "database_bytes": sum(p.stat().st_size for p in Path(directory).glob("*.db*")),
            "unique_events": UNIQUE,
            "projections": UNIQUE * 4,
            "memory_episodes": UNIQUE,
        }


def isolated_trial(workers):
    completed = subprocess.run(
        [sys.executable, "-B", "-m", "scripts.benchmark_portfolio_concurrency", "--trial-workers", str(workers)],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    result = json.loads(completed.stdout)
    assert result["workers"] == workers
    if sys.platform == "linux":
        assert result["process_peak_rss_bytes"] > 0
    return result


def benchmark():
    # Each worker count occupies each run position twice. Every trial has a fresh database.
    orders = list(permutations(WORKERS))
    trials = []
    for repetition, order in enumerate(orders, start=1):
        for workers in order:
            trials.append({"repetition": repetition, **isolated_trial(workers)})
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
                "median_queue_p95_ms": statistics.median(row["queue_wait"]["p95_ms"] for row in rows),
                "median_submission_to_receipt_p95_ms": statistics.median(
                    row["submission_to_receipt_latency"]["p95_ms"] for row in rows
                ),
                "median_process_peak_rss_bytes": (
                    statistics.median(row["process_peak_rss_bytes"] for row in rows)
                    if sys.platform == "linux"
                    else None
                ),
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
        "queue_scope": "submission to worker start; includes executor scheduling, not GitHub queue",
        "submission_to_receipt_scope": "submission to receipt validation within worker",
        "rss_scope": "Linux kernel process lifetime peak RSS (KiB converted to bytes); fresh process per trial; includes imports, setup, integrity checks and cleanup; not container or host memory",
        "machine": platform.machine(),
        "cpu_scope": "process CPU including executor setup and teardown, excluding integrity checks",
        "storage_scope": "database and matching sidecar bytes after integrity checks",
        "trial_order": orders,
        "summary": summary,
        "trials": trials,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial-workers", type=int, choices=WORKERS)
    args = parser.parse_args()
    if args.trial_workers is None:
        result = benchmark()
    else:
        result = trial(args.trial_workers)
        result["process_peak_rss_bytes"] = None
        if sys.platform == "linux":
            import resource

            result["process_peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    print(json.dumps(result, sort_keys=True, allow_nan=False))
