"""Bounded concurrent ingestion baseline on disposable SQLite databases."""

import json
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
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

        started = time.perf_counter_ns()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(ingest, values))
        elapsed = (time.perf_counter_ns() - started) / 1e9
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
            "unique_events": UNIQUE,
            "projections": UNIQUE * 4,
            "memory_episodes": UNIQUE,
        }


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "scope": "synthetic threaded SQLite baseline; not live distributed throughput",
                "trials": [trial(workers) for workers in WORKERS],
            },
            sort_keys=True,
            allow_nan=False,
        )
    )
