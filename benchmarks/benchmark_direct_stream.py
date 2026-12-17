"""Off-host benchmark of the real direct_stream.infer with scripted HTTP.

Copy this harness outside the checkout, then run it against each clean revision:
    python /tmp/benchmark_direct_stream.py --source-root /path/to/checkout
Use identical Python/dependencies and hardware. Compare JSON receipts, not live
model latency. No network, paid provider, production data or service is used.
"""
import argparse
import asyncio
import hashlib
import json
import math
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def summarize(samples):
    ordered = sorted(samples)
    return {
        "median_ms": statistics.median(ordered) / 1e6,
        "p95_ms": ordered[math.ceil(.95 * len(ordered)) - 1] / 1e6,
        "samples_ns": samples,
    }


def fixture(count, width):
    chunks = [" " if i < 2 else ("界" if i % 7 == 0 else "a") * width
              for i in range(count)]
    chunks.append("")
    lines = [json.dumps({"message": {"content": value}}) for value in chunks[:-1]]
    lines.append(json.dumps({"message": {"content": ""}, "done": True,
                             "prompt_eval_count": 1, "eval_count": count}))
    snapshots = []
    accumulated = ""
    last_time = None
    last_size = 0
    for i, value in enumerate(chunks):
        accumulated += value
        now = i * .002
        if accumulated.strip() and (last_time is None or now - last_time >= .4
                                    or len(accumulated) - last_size >= 120):
            snapshots.append(accumulated)
            last_time, last_size = now, len(accumulated)
    return lines, accumulated, snapshots


def invoke(stream, lines, count, progress):
    clock = [0.0]
    dispatches, completions = [], []

    class FakeHTTP:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        def stream(self, method, url, **kwargs):
            require(method == "POST" and url == "http://fixture.invalid/api/chat",
                    "unexpected route")
            return self

        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            for i, line in enumerate(lines):
                clock[0] = i * .002
                yield line

    def dispatch(receipt):
        dispatches.append(receipt)
        return True

    settings = SimpleNamespace(ollama_base_url="http://fixture.invalid",
                               keep_alive="2m", context_tokens=8192,
                               max_output_tokens=4096)
    job = {"prompt": "synthetic benchmark", "timeout_seconds": 30}
    provider = SimpleNamespace(name="fixture", model="fixture")
    with patch.object(stream, "time", SimpleNamespace(monotonic=lambda: clock[0])), \
         patch.object(stream.httpx, "AsyncClient", FakeHTTP):
        result = asyncio.run(stream.infer(
            job, provider, settings=settings, capacity=lambda _: None,
            options=lambda: {}, progress=progress, dispatch=dispatch,
            completion=completions.append,
        ))
    require(len(dispatches) == 1 and dispatches == completions, "receipt mismatch")
    require(result["input_tokens"] == 1 and result["output_tokens"] == count,
            "fixture usage mismatch")
    return result["result"]


def benchmark(stream, count, width, repetitions):
    lines, expected, snapshots = fixture(count, width)
    observed = []
    require(invoke(stream, lines, count, observed.append) == expected,
            "final output mismatch")
    require(observed == snapshots, "progress snapshot mismatch")

    def trial():
        lengths = []
        actual = invoke(stream, lines, count, lambda value: lengths.append(len(value)))
        return actual, lengths

    expected_lengths = [len(value) for value in snapshots]
    for _ in range(2):
        require(trial() == (expected, expected_lengths), "warmup mismatch")
    wall, cpu = [], []
    for _ in range(repetitions):
        c, t = time.process_time_ns(), time.perf_counter_ns()
        actual = trial()
        wall.append(time.perf_counter_ns() - t)
        cpu.append(time.process_time_ns() - c)
        require(actual == (expected, expected_lengths), "timed trial mismatch")
    tracemalloc.start()
    try:
        actual = trial()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    require(actual == (expected, expected_lengths), "memory trial mismatch")
    return {
        "chunks": count, "characters_per_nonblank_chunk": width,
        "output_characters": len(expected), "progress_snapshots": len(snapshots),
        "output_sha256": hashlib.sha256(expected.encode()).hexdigest(),
        "wall": summarize(wall), "cpu": summarize(cpu),
        "python_traced_peak_bytes": peak,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=Path.cwd())
    parser.add_argument("--repetitions", type=int, default=9)
    args = parser.parse_args()
    if not 3 <= args.repetitions <= 31:
        parser.error("repetitions must be 3..31")
    root = args.source_root.resolve()
    def git(*args):
        return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()
    require(not git("status", "--porcelain", "--untracked-files=all", "--", "app"),
            "app source must be clean")
    sys.path.insert(0, str(root))
    from app import direct_stream
    require(Path(direct_stream.__file__).resolve() == root / "app/direct_stream.py",
            "wrong source checkout imported")
    import httpx
    result = {
        "schema": "orqevia.direct-stream-fixture-benchmark.v1",
        "source_commit": git("rev-parse", "HEAD"),
        "direct_stream_sha256": hashlib.sha256(Path(direct_stream.__file__).read_bytes()).hexdigest(),
        "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "python": platform.python_version(), "httpx": httpx.__version__,
        "platform": platform.platform(), "repetitions": args.repetitions,
        "scope": "actual direct_stream.infer with synthetic HTTP and uncoordinated text jobs",
        "memory_scope": "one separate Python allocation trace; not process RSS",
        "real_model_calls": 0, "production_verified": False,
        "results": [benchmark(direct_stream, count, width, args.repetitions)
                    for count in (256, 1024, 4096) for width in (1, 16)],
    }
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
