"""Offline orchestration microbenchmark; not a model or quality qualification."""

import hashlib
import json
import os
import platform
import statistics
import tempfile
import time
import tracemalloc
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.multi_specialist import MultiSpecialistRuntime, SPECIALISTS


class Authority:
    def resolve_path(self, role, intent):
        return [role]

    def begin_path(self, *args, **kwargs):
        pass

    def stage(self, **kwargs):
        pass


class Gateway:
    """Synthetic deterministic responses; no network or real guardian."""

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


def trial(required, selected, workers, memory=False, declared=None, *, automatic=False, intent):
    gateway = Gateway()
    runtime = MultiSpecialistRuntime(gateway=gateway, authority_runtime=Authority(), workers=workers)
    if memory:
        tracemalloc.start()
    start, cpu = time.perf_counter_ns(), time.process_time_ns()
    result = None
    denial = None
    declaration = None
    if selected is not None and not automatic:
        declaration = required if declared is None else declared
    try:
        result = runtime.run(
            intent=intent,
            specialists=None if automatic else selected,
            select_qualified_specialists=automatic,
            required_specialists=declaration,
        )
    except ValueError as exc:
        if str(exc) != "selected specialists omit declared required roles" and "abstain" not in str(exc):
            raise
        denial = str(exc)
    elapsed, consumed = (time.perf_counter_ns() - start) / 1e6, (time.process_time_ns() - cpu) / 1e6
    peak = tracemalloc.get_traced_memory()[1] if memory else None
    if memory:
        tracemalloc.stop()
    observed = set(json.loads(result["synthesis"]["text"])) if result is not None else set()
    return {
        "calls": gateway.calls,
        "prompt_chars": gateway.chars,
        "latency_ms": elapsed,
        "cpu_ms": consumed,
        "peak_traced_bytes": peak,
        "correct": set(required) <= observed,
        "missing": sorted(set(required) - observed),
        "independently_verified": result["independently_verified"] if result is not None else False,
        "abstained": denial is not None,
        "denial": denial,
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
    out["incorrect_answer"] = sum(not r["correct"] and not r["abstained"] for r in rows)
    out["trials"] = len(rows)
    return out


def main():
    cases = [
        ("aligned_two", ["research", "engineering"], ["engineering", "research"], None),
        ("aligned_three", ["research", "engineering", "data"], ["data", "engineering", "research"], None),
        ("adverse_omitted_role", ["research", "engineering", "economic"], ["research", "engineering"], None),
        (
            "adverse_incomplete_declaration",
            ["research", "engineering", "economic"],
            ["research", "engineering"],
            ["research", "engineering"],
        ),
        ("explicit_all", list(SPECIALISTS), list(reversed(SPECIALISTS)), None),
    ]
    report = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "description": "synthetic task-pinned coverage; author-written fixtures; selected worker capped at one; balanced paired runs; separately traced allocation trials; p95 nearest rank; no paid or live inference",
        "cases": [],
    }
    with (
        tempfile.TemporaryDirectory() as directory,
        patch.dict(
            os.environ, {"ORQEVIA_SELECTIVE_SPECIALISTS_ENABLED": "1", "ORQEVIA_RESOURCE_GUARDIAN_PROFILE": "fixture"}
        ),
    ):
        for workers in (1, 3):
            for name, required, selected, declared in cases:
                intent = f"Offline evidence reconciliation: {name}"
                payload = {"intent": intent, "context": "", "evidence": "", "deep": False}
                task_digest = hashlib.sha256(
                    json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
                ).hexdigest()
                receipt = {
                    "schema": "orqevia.specialist-coverage.v1",
                    "task_sha256": task_digest,
                    "required_roles": required,
                    "review_evidence_sha256": "a" * 64,
                }
                raw = json.dumps(receipt).encode()
                receipt_path = Path(directory) / "coverage.json"
                receipt_path.write_bytes(raw)
                os.environ["ORQEVIA_SPECIALIST_COVERAGE_RECEIPT"] = str(receipt_path)
                os.environ["ORQEVIA_SPECIALIST_COVERAGE_SHA256"] = hashlib.sha256(raw).hexdigest()
                rows = {"default": [], "selected": []}
                traced = {"default": [], "selected": []}
                for memory, repeats, target in ((False, 20, rows), (True, 6, traced)):
                    for i in range(repeats):
                        order = ("default", "selected") if i % 2 == 0 else ("selected", "default")
                        for mode in order:
                            target[mode].append(
                                trial(
                                    required,
                                    None if mode == "default" else selected,
                                    workers,
                                    memory,
                                    declared,
                                    automatic=mode == "selected" and name.startswith("aligned"),
                                    intent=intent,
                                )
                            )
                report["cases"].append(
                    {
                        "case": name,
                        "workers": workers,
                        "required": required,
                        "declared": required if declared is None else declared,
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
