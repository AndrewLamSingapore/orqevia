"""Paired real notebook retrieval benchmark; isolated SQLite and stub vectors."""

import argparse
import hashlib
import importlib.util
import json
import os
import platform
import sqlite3
import statistics
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

COUNT = 160
VECTOR = [1.0, 2.0, 3.0, 4.0] * 192
QUERY = "cobalt"
REPETITIONS = 6


def load(path, name):
    spec = importlib.util.spec_from_file_location("app." + name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load notebook source")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def invoke(store, principal):
    calls = []

    def embed(text):
        if text != QUERY:
            raise AssertionError("Unexpected embedding input")
        calls.append(text)
        return VECTOR

    store._embedder = embed
    result = store.search(principal, QUERY, agent_id="a01", sections=["lessons_learned"], limit=20)
    return result, calls


def measure(stores, principals, expected, case):
    samples = [{"cpu_ns": [], "wall_ns": []} for _ in stores]
    for i in range(REPETITIONS):
        for side in range(2) if i % 2 == 0 else reversed(range(2)):
            start_cpu, start_wall = time.process_time_ns(), time.perf_counter_ns()
            actual = invoke(stores[side], principals[side])
            samples[side]["cpu_ns"].append(time.process_time_ns() - start_cpu)
            samples[side]["wall_ns"].append(time.perf_counter_ns() - start_wall)
            if actual != expected:
                raise AssertionError("Notebook result or inference parity failed")
    for store, principal, sample in zip(stores, principals, samples, strict=True):
        original = store._embedding_dimensions
        counts = []

        def counted(vector):
            counts.append(1)
            return original(vector)

        store._embedding_dimensions = counted
        try:
            if invoke(store, principal) != expected:
                raise AssertionError("Counted retrieval parity failed")
        finally:
            store._embedding_dimensions = original
        sample["vector_validations"] = len(counts)
        sample["median_cpu_ms"] = statistics.median(sample["cpu_ns"]) / 1e6
        sample["median_wall_ms"] = statistics.median(sample["wall_ns"]) / 1e6
    if case == "indexed":
        # Canonical main already short-circuits preflight. Preserve that bound
        # on both source revisions rather than requiring the retired extra pass.
        assert samples[0]["vector_validations"] == COUNT + 2
        assert samples[1]["vector_validations"] == COUNT + 2
    else:
        assert samples[0]["vector_validations"] == samples[1]["vector_validations"] == 0
    return {
        "case": case,
        "before": samples[0],
        "after": samples[1],
        "candidate_count": expected[0]["retrieval"]["candidate_count"],
        "output_sha256": hashlib.sha256(json.dumps(expected, sort_keys=True).encode()).hexdigest(),
        "stub_calls_per_search": len(expected[1]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, required=True)
    parser.add_argument("--after", type=Path, required=True)
    args = parser.parse_args()
    sources = [args.before.resolve(), args.after.resolve()]
    modules = [load(path, f"_notebook_bench_{i}") for i, path in enumerate(sources)]
    os.environ["ORQEVIA_EMBED_MODEL"] = "synthetic-notebook-fixture"
    results = []
    with tempfile.TemporaryDirectory(prefix="notebook-bench-") as directory:
        root = Path(directory)
        original = modules[0].AgentNotebookStore(root / "fixture.db", embedder=lambda _: VECTOR)
        principal = modules[0].NotebookPrincipal("a01", "AGENT", "a01")
        for i in range(COUNT):
            original.add_record(
                principal,
                agent_id="a01",
                section="lessons_learned",
                content={"lesson": f"cobalt synthetic fixture {i}"},
                source="fixture",
                verification_status="verified_execution",
                confidence=1.0,
            )
        for case in ("indexed", "wrong_model"):
            stores, principals = [], []
            for i, module in enumerate(modules):
                path = root / f"{case}-{i}.db"
                with closing(original.connect()) as src, closing(sqlite3.connect(path)) as dst:
                    src.backup(dst)
                    if case == "wrong_model":
                        with dst:
                            dst.execute("UPDATE agent_memory_records SET embedding_model='other'")
                stores.append(module.AgentNotebookStore(path, embedder=lambda _: VECTOR))
                principals.append(module.NotebookPrincipal("a01", "AGENT", "a01"))
            expected = invoke(stores[0], principals[0])
            assert expected[0]["retrieval"]["candidate_count"] == COUNT
            assert expected[0]["results"]
            assert len(expected[1]) == (1 if case == "indexed" else 0)
            assert expected[0]["retrieval"]["mode"] == ("hybrid" if case == "indexed" else "lexical_fallback")
            results.append(measure(stores, principals, expected, case))
    print(
        json.dumps(
            {
                "scope": "actual isolated notebook search, stub embeddings only",
                "records": COUNT,
                "dimensions": len(VECTOR),
                "repetitions": REPETITIONS,
                "source_sha256": [hashlib.sha256(p.read_bytes()).hexdigest() for p in sources],
                "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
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
