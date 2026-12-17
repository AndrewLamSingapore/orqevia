"""Bounded concurrent ingestion baseline on disposable SQLite databases."""

import argparse
import hashlib
import json
import os
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import permutations
from pathlib import Path

from app import event_fabric
from app.event_fabric import EventFabric
from scripts.benchmark_portfolio_fabric import event, summarize

UNIQUE = 40
WORKERS = (1, 2, 4)
WORKLOADS = ("mixed", "fresh", "replay")


def trial(workers, workload="mixed", profile_sql=False):
    with tempfile.TemporaryDirectory(prefix="portfolio-concurrency-") as directory:
        fabric = EventFabric(str(Path(directory) / "events.db"))
        unique = UNIQUE if workload == "mixed" else UNIQUE * 2
        values = [event(index) for index in range(unique) for _ in range(2 if workload == "mixed" else 1)]
        if workload == "replay":
            for value in values:
                receipt = fabric.ingest(value)
                assert receipt["inserted"] and receipt["projected"]

        local = threading.local()

        if profile_sql:
            # Diagnostic connections use the same SQLite defaults and row factory.
            # Instrument only disposable benchmark connections, never runtime code.
            class ProfiledConnection(sqlite3.Connection):
                def execute(self, sql, parameters=()):
                    verb = sql.lstrip().split(None, 1)[0].upper()
                    if verb not in {"BEGIN", "INSERT", "UPDATE", "DELETE", "REPLACE"}:
                        return super().execute(sql, parameters)
                    started = time.perf_counter_ns()
                    try:
                        return super().execute(sql, parameters)
                    finally:
                        local.samples.append(
                            (f"{self.scope}:{verb}", time.perf_counter_ns() - started)
                        )

                def __exit__(self, exc_type, exc_value, traceback):
                    if not self.in_transaction:
                        return super().__exit__(exc_type, exc_value, traceback)
                    started = time.perf_counter_ns()
                    try:
                        return super().__exit__(exc_type, exc_value, traceback)
                    finally:
                        local.samples.append(
                            (f"{self.scope}:transaction_exit", time.perf_counter_ns() - started)
                        )

            def connect(path, scope):
                db = sqlite3.connect(path, factory=ProfiledConnection)
                db.row_factory = sqlite3.Row
                db.scope = scope
                return db

            fabric.connect = lambda: connect(fabric.path, "events")
            fabric.memory.connect = lambda: connect(fabric.memory.path, "memory")
            local.samples = []

        def ingest(value, submitted):
            if profile_sql:
                local.samples = []
            started = time.perf_counter_ns()
            receipt = fabric.ingest(value)
            elapsed = time.perf_counter_ns() - started
            if (
                receipt["event_id"] != value["event_id"]
                or not receipt["projected"]
                or len(receipt["projections"]) != 4
            ):
                raise AssertionError("Incomplete or mismatched concurrent receipt")
            return (
                elapsed,
                receipt["inserted"],
                started - submitted,
                time.perf_counter_ns() - submitted,
                local.samples if profile_sql else [],
            )

        cpu_started = time.process_time_ns()
        started = time.perf_counter_ns()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [pool.submit(ingest, value, time.perf_counter_ns()) for value in values]
            results = [future.result() for future in futures]
        elapsed = (time.perf_counter_ns() - started) / 1e9
        cpu_ns = time.process_time_ns() - cpu_started
        expected_inserts = 0 if workload == "replay" else unique
        if sum(inserted for _, inserted, _, _, _ in results) != expected_inserts:
            raise AssertionError("Concurrent inbox deduplication failed")
        timings = {}
        for _, _, _, _, samples in results:
            for category, duration in samples:
                timings.setdefault(category, []).append(duration)
        if fabric.recover_pending()["attempted"]:
            raise AssertionError("Incomplete projections remain")
        expected_ids = {value["event_id"] for value in values}
        with closing(fabric.connect()) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert {row[0] for row in db.execute("SELECT event_id FROM portfolio_events")} == expected_ids
            assert db.execute("SELECT count(*) FROM event_projections").fetchone()[0] == unique * 4
            assert (
                db.execute("SELECT count(*) FROM event_projections WHERE status='projected'").fetchone()[0]
                == unique * 4
            )
            assert db.execute("SELECT count(*) FROM semantic_graph_nodes").fetchone()[0] == unique
            assert db.execute("SELECT count(*) FROM event_evaluations").fetchone()[0] == unique
        with closing(fabric.memory.connect()) as db:
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            episodes = [
                json.loads(row[0])["event_id"] for row in db.execute("SELECT content_json FROM episodic_memory")
            ]
            assert len(episodes) == unique and set(episodes) == expected_ids
            assert db.execute("SELECT count(*) FROM durable_memory").fetchone()[0] == 0
        return {
            "workers": workers,
            "event_fabric_sha256": hashlib.sha256(Path(event_fabric.__file__).read_bytes()).hexdigest(),
            "workload": workload,
            "profile_sql": profile_sql,
            "latency": summarize([duration for duration, _, _, _, _ in results]),
            "queue_wait": summarize([wait for _, _, wait, _, _ in results]),
            "submission_to_receipt_latency": summarize([total for _, _, _, total, _ in results]),
            "sql_timings": {
                category: {**summarize(samples), "total_ms": round(sum(samples) / 1e6, 6)}
                for category, samples in sorted(timings.items())
            },
            "deliveries_per_second": round(len(results) / elapsed, 3),
            "cpu_ms_per_delivery": round(cpu_ns / len(results) / 1e6, 6),
            "wall_seconds": elapsed,
            "database_bytes": sum(p.stat().st_size for p in Path(directory).glob("*.db*")),
            "unique_events": unique,
            "projections": unique * 4,
            "memory_episodes": unique,
        }


def isolated_trial(workers, workload="mixed", profile_sql=False, source_root=None):
    root = source_root or Path(__file__).resolve().parents[1]
    command = [
        sys.executable,
        "-B",
        str(Path(__file__).resolve()),
        "--trial-workers",
        str(workers),
        "--workload",
        workload,
    ]
    if profile_sql:
        command.append("--profile-sql")
    completed = subprocess.run(
        command,
        cwd=root,
        env={**os.environ, "PYTHONPATH": str(root)},
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    result = json.loads(completed.stdout)
    assert result["event_fabric_sha256"] == hashlib.sha256((root / "app/event_fabric.py").read_bytes()).hexdigest()
    assert result["workers"] == workers
    assert result["workload"] == workload and result["profile_sql"] == profile_sql
    if sys.platform == "linux":
        assert result["process_peak_rss_bytes"] > 0
    return result


def benchmark(workload="mixed", profile_sql=False):
    # Each worker count occupies each run position twice. Every trial has a fresh database.
    orders = list(permutations(WORKERS))
    trials = []
    for repetition, order in enumerate(orders, start=1):
        for workers in order:
            trials.append({"repetition": repetition, **isolated_trial(workers, workload, profile_sql)})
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
        "workload": workload,
        "profile_sql": profile_sql,
        "sql_timing_scope": (
            "Wall time of write statements (including implicit lock acquisition), explicit BEGIN, "
            "and transaction context exit; not isolated lock-wait or lock-hold time. "
            "Instrumented trials include observer overhead; compare within matching profiles only."
        ),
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


def paired_replay(baseline, locked=None):
    """Compare the same harness and fixtures against verified source trees."""
    roots = {"before": baseline.resolve(), "after": Path(__file__).resolve().parents[1]}
    if locked is not None:
        roots["locked"] = locked.resolve()
    trials = []
    # Compare fresh and mixed admission as well as replay, without profiler overhead.
    # Compare SQL write timing on both revisions for all workloads, separately
    # from the uninstrumented throughput and latency trials.
    for workload, profile_sql in (("replay", False), ("mixed", False), ("fresh", False),
                                  ("replay", True), ("mixed", True), ("fresh", True)):
        for repetition, order in enumerate(permutations(WORKERS), start=1):
            if locked is not None and not profile_sql:
                sides = tuple(permutations(roots))[repetition - 1]
            else:
                sides = ("before", "after") if repetition % 2 else ("after", "before")
            for workers in order:
                for side in sides:
                    result = isolated_trial(workers, workload, profile_sql, roots[side])
                    trials.append({"repetition": repetition, "side": side, **result})
    return {
        "scope": "paired synthetic replay, mixed and fresh; separate matched SQL-profiled trials for all workloads",
        "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "source_commits": {
            side: subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip()
            for side, root in roots.items()
        },
        "trials": trials,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trial-workers", type=int, choices=WORKERS)
    parser.add_argument("--workload", choices=WORKLOADS, default="mixed")
    parser.add_argument("--profile-sql", action="store_true")
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--compare-replay-root", type=Path)
    parser.add_argument("--compare-locked-root", type=Path)
    args = parser.parse_args()
    if args.compare_locked_root is not None and args.compare_replay_root is None:
        parser.error("--compare-locked-root requires --compare-replay-root")
    if args.compare_replay_root is not None:
        if args.trial_workers is not None or args.diagnostics:
            parser.error("--compare-replay-root requires standalone comparison mode")
        result = paired_replay(args.compare_replay_root, args.compare_locked_root)
    elif args.diagnostics:
        if args.trial_workers is not None:
            parser.error("--diagnostics cannot be combined with --trial-workers")
        result = {"workloads": [benchmark(workload, True) for workload in WORKLOADS]}
    elif args.trial_workers is None:
        result = benchmark(args.workload, args.profile_sql)
    else:
        result = trial(args.trial_workers, args.workload, args.profile_sql)
        result["process_peak_rss_bytes"] = None
        if sys.platform == "linux":
            import resource

            result["process_peak_rss_bytes"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
    print(json.dumps(result, sort_keys=True, allow_nan=False))
