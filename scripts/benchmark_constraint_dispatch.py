"""Offline paired dispatch benchmark; no real model or network calls."""

from __future__ import annotations

import json
import math
import platform
import statistics
import time
from types import SimpleNamespace

from app.hyper_inference.hybrid_constraints import propose, solve
from scripts.evaluate_hybrid_constraints import cases, oracle


class Gateway:
    def __init__(self, response: str):
        self.response = response
        self.calls = 0

    def local(self, **kwargs):
        self.calls += 1
        return SimpleNamespace(text=self.response)


def timing(values):
    ordered = sorted(values)
    return {
        "p50_us": round(statistics.median(ordered) / 1000, 3),
        "p95_us": round(ordered[math.ceil(0.95 * len(ordered)) - 1] / 1000, 3),
    }


def evaluate():
    fixtures = [(case_id, problem, oracle(problem)) for case_id, problem in cases()]
    results = []
    for budget in (1, 3, 10000):
        for mode in ("abstain", "oracle_witness"):
            metrics = {
                name: {"calls": 0, "correct": 0, "unknown": 0, "wall": [], "cpu": []}
                for name in ("proposal_first", "symbolic_first")
            }
            for repetition in range(5):
                for case_id, problem, witnesses in fixtures:
                    witness = witnesses[0] if mode == "oracle_witness" and witnesses else None
                    raw = json.dumps({"assignment": witness})
                    kwargs = {
                        "task_id": case_id,
                        "agent_permissions": {"reason.advisory"},
                        "max_nodes": budget,
                    }
                    answers = {}
                    order = tuple(metrics)
                    if repetition % 2:
                        order = order[::-1]
                    for name in order:
                        gateway = Gateway(raw)
                        cpu_start = time.process_time_ns()
                        wall_start = time.perf_counter_ns()
                        if name == "proposal_first":
                            proposal = propose(problem, gateway=gateway, task_id=case_id)
                            answer = solve(problem, proposal=proposal, **kwargs)
                        else:
                            answer = solve(problem, gateway=gateway, **kwargs)
                        wall_ns = time.perf_counter_ns() - wall_start
                        cpu_ns = time.process_time_ns() - cpu_start
                        row = metrics[name]
                        row["wall"].append(wall_ns)
                        row["cpu"].append(cpu_ns)
                        row["calls"] += gateway.calls
                        expected = "SAT" if witnesses else "UNSAT"
                        valid = answer["status"] == expected and (
                            expected != "SAT" or answer["assignment"] in witnesses
                        )
                        row["correct"] += int(valid)
                        row["unknown"] += int(answer["status"] == "UNKNOWN")
                        assert valid or answer["status"] == "UNKNOWN", "incorrect definite result"
                        assert not answer["grants_authority"]
                        assert not answer["production_verified"]
                        assert gateway.calls <= 1
                        answers[name] = answer["status"]
                        if name == "symbolic_first" and answer["proposal_status"] == "not_requested":
                            assert gateway.calls == 0
                    assert answers["proposal_first"] == answers["symbolic_first"], "status parity failed"
            count = len(fixtures) * 5
            baseline, candidate = metrics.values()
            assert baseline["calls"] == count
            assert candidate["calls"] <= baseline["calls"]
            if budget == 10000:
                assert candidate["calls"] == 0
                assert candidate["correct"] == count
            results.append(
                {
                    "node_budget": budget,
                    "gateway_fixture": mode,
                    "evaluations_per_method": count,
                    "avoided_gateway_calls": baseline["calls"] - candidate["calls"],
                    "methods": {
                        name: {
                            "gateway_calls": row["calls"],
                            "correct": row["correct"],
                            "unknown": row["unknown"],
                            "wall": timing(row["wall"]),
                            "cpu": timing(row["cpu"]),
                        }
                        for name, row in metrics.items()
                    },
                }
            )
    return {
        "schema": "paired_constraint_dispatch.v1",
        "scope": "27 existing synthetic fixtures, five repeated timings per scenario",
        "baseline": "proposal-first comparator, not an independently executed historical checkout",
        "gateway": "in-process stub; oracle mode supplies an artificial correct witness",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "real_model_latency_measured": False,
        "peak_memory_measured": False,
        "production_verified": False,
        "results": results,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, allow_nan=False))
