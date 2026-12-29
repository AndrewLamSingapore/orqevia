"""Offline orchestration microbenchmark; not a model or quality qualification."""

import hashlib
import json
import os
import platform
import statistics
import tempfile
from pathlib import Path
import time
import tracemalloc
from types import SimpleNamespace
from unittest.mock import patch

from app.multi_specialist import CoverageAbstention, MultiSpecialistRuntime, SPECIALISTS, specialist_task_digest


class Authority:
    def resolve_path(self, role, intent):
        return [role]

    def begin_path(self, *args, **kwargs):
        pass

    def stage(self, **kwargs):
        pass


class Gateway:
    """Synthetic deterministic responses; no network or real guardian."""

    local_fast = "fixture-fast"
    local_deep = "fixture-deep"

    def __init__(self):
        self.calls = 0
        self.chars = 0

    def local(self, *, stage, prompt, **kwargs):
        self.calls += 1
        self.chars += len(prompt)
        if stage.startswith("specialist:"):
            role = stage.split(":")[1]
            answer = role + ":fact " + hashlib.sha256(prompt.encode()).hexdigest() * 15
        elif stage == "specialist_critique":
            answer = "fixture critique; missing evidence is a limitation"
        else:
            payload = prompt.split("Untrusted specialist contributions (JSON):\n", 1)[1]
            rows, _ = json.JSONDecoder().raw_decode(payload)
            answer = json.dumps(
                [r["role"] for r in rows if r["status"] == "completed" and r["text"].startswith(r["role"] + ":fact ")]
            )
        return SimpleNamespace(as_dict=lambda: {"text": answer, "provider": "fixture", "model": "offline"})


def trial(required, selected, workers, memory=False):
    gateway = Gateway()
    runtime = MultiSpecialistRuntime(gateway=gateway, authority_runtime=Authority(), workers=workers)
    if memory:
        tracemalloc.start()
    start, cpu = time.perf_counter_ns(), time.process_time_ns()
    try:
        result = runtime.run(intent="Offline evidence reconciliation", specialists=selected)
    except CoverageAbstention:
        result = None
    elapsed, consumed = (time.perf_counter_ns() - start) / 1e6, (time.process_time_ns() - cpu) / 1e6
    peak = tracemalloc.get_traced_memory()[1] if memory else None
    if memory:
        tracemalloc.stop()
    observed = set(json.loads(result["synthesis"]["text"])) if result else set()
    return {
        "calls": gateway.calls,
        "prompt_chars": gateway.chars,
        "latency_ms": elapsed,
        "cpu_ms": consumed,
        "peak_traced_bytes": peak,
        "correct": set(required) <= observed,
        "missing": sorted(set(required) - observed),
        "independently_verified": result["independently_verified"] if result else False,
        "abstained": result is None,
    }


def summary(rows):
    out = {}
    for key in ("calls", "prompt_chars", "cpu_ms", "latency_ms", "peak_traced_bytes"):
        values = sorted(r[key] for r in rows if r[key] is not None)
        if values:
            out[key] = {
                "median": statistics.median(values),
                "p95": values[-1] if len(values) < 20 else values[(95 * len(values) + 99) // 100 - 1],
            }
    out["correct"] = sum(r["correct"] for r in rows)
    out["abstained"] = sum(r["abstained"] for r in rows)
    out["trials"] = len(rows)
    return out


def main():
    cases = [
        ("aligned_two", ["research", "engineering"], ["engineering", "research"]),
        ("aligned_three", ["research", "engineering", "data"], ["data", "engineering", "research"]),
        ("adverse_omitted_role", ["research", "engineering", "economic"], ["research", "engineering"]),
        ("explicit_all", list(SPECIALISTS), list(reversed(SPECIALISTS))),
    ]
    report = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "description": "author-written fixtures; balanced paired runs; separately traced allocation trials; p95 nearest rank; no paid or live inference",
        "cases": [],
    }
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(
            os.environ, {"ORQEVIA_SELECTIVE_SPECIALISTS_ENABLED": "1", "ORQEVIA_RESOURCE_GUARDIAN_PROFILE": "fixture"}
        ),
    ):
        profile = Path(tmp) / "coverage.json"
        for workers in (1, 3):
            for name, required, selected in cases:
                # Author-written oracle explicitly defines needed roles; never a real qualification receipt.
                receipt = {
                    "schema_version": "1.0",
                    "task_sha256": specialist_task_digest(
                        "Offline evidence reconciliation", "", "", False, Gateway.local_fast, Gateway.local_deep
                    ),
                    "roles": required,
                    "valid_until": int(time.time()) + 600,
                    "evaluation_sha256": "a" * 64,
                }
                raw = json.dumps(receipt).encode()
                profile.write_bytes(raw)
                os.environ["ORQEVIA_SPECIALIST_COVERAGE_PROFILE"] = str(profile)
                os.environ["ORQEVIA_SPECIALIST_COVERAGE_SHA256"] = hashlib.sha256(raw).hexdigest()
                rows = {"default": [], "selected": []}
                traced = {"default": [], "selected": []}
                for memory, repeats, target in ((False, 20, rows), (True, 6, traced)):
                    for i in range(repeats):
                        order = ("default", "selected") if i % 2 == 0 else ("selected", "default")
                        for mode in order:
                            target[mode].append(
                                trial(required, None if mode == "default" else selected, workers, memory)
                            )
                report["cases"].append(
                    {
                        "case": name,
                        "workers": workers,
                        "required": required,
                        "selected": selected,
                        "timing_trials": rows,
                        "memory_trials": traced,
                        "timing_summary": {k: summary(v) for k, v in rows.items()},
                        "memory_summary": {k: summary(v) for k, v in traced.items()},
                    }
                )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
