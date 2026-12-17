"""Bounded, disposable portfolio fabric performance baseline; never uses live databases."""

import hashlib
import json
import math
import platform
import sqlite3
import statistics
import tempfile
import time
from contextlib import closing
from pathlib import Path

from app import event_fabric
from app.event_fabric import EventFabric

SOURCES = ("orqevia", "the-portal", "velyqua", "game-platform", "authority-engine")
COUNT = 100
RECOVERY_COUNT = 20


def event(index):
    return {
        "schema_version": "1.0.0",
        "event_id": f"benchmark-fixture-{index:04d}",
        "event_type": "qualification.fixture.recorded",
        "source": SOURCES[index % len(SOURCES)],
        "occurred_at": "2026-12-12T00:00:00Z",
        "correlation_id": "synthetic-portfolio-benchmark",
        "subject_id": f"synthetic-benchmark:{index}",
        "evidence_level": "E1",
        "provenance": ["synthetic:portfolio-benchmark"],
        "payload": {"synthetic": True, "index": index},
    }


def summarize(samples):
    ordered = sorted(samples)
    return {
        "operations": len(ordered),
        "p50_ms": round(statistics.median(ordered) / 1e6, 6),
        "p95_ms": round(ordered[math.ceil(len(ordered) * 0.95) - 1] / 1e6, 6),
        "max_ms": round(ordered[-1] / 1e6, 6),
    }


def measure(fabric, values, *, inserted):
    samples = []
    cpu_started = time.process_time_ns()
    for value in values:
        start = time.perf_counter_ns()
        receipt = fabric.ingest(value)
        samples.append(time.perf_counter_ns() - start)
        if (
            receipt["inserted"] is not inserted
            or receipt["projected"] is not True
            or receipt["event_id"] != value["event_id"]
            or len(receipt["projections"]) != 4
        ):
            raise AssertionError("Incorrect ingestion or replay receipt")
    return {**summarize(samples), "cpu_ms": (time.process_time_ns() - cpu_started) / 1e6}


def benchmark():
    with tempfile.TemporaryDirectory(prefix="portfolio-fabric-benchmark-") as directory:
        path = str(Path(directory) / "events.db")
        fabric = EventFabric(path)
        values = [event(i) for i in range(COUNT)]
        fresh = measure(fabric, values, inserted=True)
        replay = measure(EventFabric(path), reversed(values), inserted=False)
        original = fabric._memory

        def interrupted(value):
            original(value)
            raise RuntimeError("synthetic interruption after committed memory write")

        fabric._memory = interrupted
        try:
            for index in range(COUNT, COUNT + RECOVERY_COUNT):
                receipt = fabric.ingest(event(index))
                if receipt["projected"] is not False:
                    raise AssertionError("Fault injection did not interrupt projection")
        finally:
            fabric._memory = original

        reopened = EventFabric(path)
        cpu_started = time.process_time_ns()
        start = time.perf_counter_ns()
        recovered = reopened.recover_pending(limit=RECOVERY_COUNT)
        recovery_ms = (time.perf_counter_ns() - start) / 1e6
        recovery_cpu_ms = (time.process_time_ns() - cpu_started) / 1e6
        if recovered["attempted"] != RECOVERY_COUNT or recovered["projected"] != RECOVERY_COUNT:
            raise AssertionError("Recovery count mismatch")
        if reopened.recover_pending()["attempted"] != 0:
            raise AssertionError("Incomplete events remain")

        total = COUNT + RECOVERY_COUNT
        with closing(reopened.connect()) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise AssertionError("Event database integrity failed")
            for table, expected in (
                ("portfolio_events", total),
                ("semantic_graph_nodes", total),
                ("event_evaluations", total),
                ("event_projections", total * 4),
            ):
                if db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] != expected:
                    raise AssertionError(f"Unexpected row count: {table}")
        with closing(reopened.memory.connect()) as db:
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise AssertionError("Memory database integrity failed")
            if db.execute("SELECT count(*) FROM episodic_memory").fetchone()[0] != total:
                raise AssertionError("Duplicate or missing memory episodes")
            if db.execute("SELECT count(*) FROM durable_memory").fetchone()[0] != 0:
                raise AssertionError("Unexpected durable promotion")

        return {
            "scope": "disposable sequential synthetic SQLite baseline; not live throughput",
            "event_fabric_sha256": hashlib.sha256(Path(event_fabric.__file__).read_bytes()).hexdigest(),
            "python": platform.python_version(),
            "sqlite": sqlite3.sqlite_version,
            "platform": platform.system(),
            "machine": platform.machine(),
            "fresh": fresh,
            "replay": replay,
            "recovery": {"operations": RECOVERY_COUNT, "batch_ms": round(recovery_ms, 6), "cpu_ms": round(recovery_cpu_ms, 6)},
            "unique_events": total,
            "projection_rows": total * 4,
            "memory_episodes": total,
            "durable_promotions": 0,
            "database_bytes": sum(p.stat().st_size for p in Path(directory).glob("*.db")),
        }


if __name__ == "__main__":
    print(json.dumps(benchmark(), sort_keys=True, allow_nan=False))
