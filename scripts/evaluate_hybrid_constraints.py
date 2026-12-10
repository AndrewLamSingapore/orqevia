"""Paired constraint-solving ablation on bounded synthetic fixtures.

Run via python -m scripts.evaluate_hybrid_constraints. Live local model calls
require --live-local; without it, neural and hybrid scores are unmeasured.
"""

from __future__ import annotations

import argparse
from itertools import product
import json
import os
import tempfile
import time
from pathlib import Path

from app.hyper_inference.hybrid_constraints import propose, solve


def cases():
    for i, (left, right) in enumerate(product(([0], [1], [0, 1]), repeat=2)):
        for op in ("eq", "neq", "lt"):
            yield (
                f"{i}-{op}",
                {
                    "variables": ["x", "y"],
                    "domains": {"x": left, "y": right},
                    "constraints": [{"type": op, "vars": ["x", "y"]}],
                },
            )


def oracle(problem):
    op = problem["constraints"][0]["type"]
    pairs = product(problem["domains"]["x"], problem["domains"]["y"])
    return [{"x": x, "y": y} for x, y in pairs if (x == y if op == "eq" else x != y if op == "neq" else x < y)]


def evaluate(gateway=None, *, limit=4, max_nodes=3):
    if type(limit) is not int or not 1 <= limit <= 27:
        raise ValueError("invalid fixture limit")
    rows = []
    for case_id, problem in list(cases())[:limit]:
        witnesses = oracle(problem)
        expected = "SAT" if witnesses else "UNSAT"
        kwargs = {"task_id": case_id, "agent_permissions": {"reason.advisory"}, "max_nodes": max_nodes}
        start = time.monotonic()
        symbolic = solve(problem, **kwargs)
        row = {
            "id": case_id,
            "expected": expected,
            "symbolic": symbolic["status"],
            "symbolic_correct": symbolic["status"] == expected
            and (expected != "SAT" or symbolic["assignment"] in witnesses),
            "symbolic_ms": round((time.monotonic() - start) * 1000, 3),
        }
        if gateway is not None:
            start = time.monotonic()
            proposal = propose(problem, gateway=gateway, task_id=case_id)
            proposal_ms = (time.monotonic() - start) * 1000
            assignment = proposal.get("assignment")
            neural = "SAT" if proposal["status"] == "proposed" else "UNKNOWN"
            neural_correct = (
                neural == "SAT"
                and type(assignment) is dict
                and all(type(v) is int for v in assignment.values())
                and assignment in witnesses
            )
            start = time.monotonic()
            hybrid = solve(problem, proposal=proposal, **kwargs)
            row.update(
                neural=neural,
                neural_correct=neural_correct,
                proposal_status=proposal["status"],
                neural_ms=round(proposal_ms, 3),
                hybrid=hybrid["status"],
                hybrid_correct=hybrid["status"] == expected
                and (expected != "SAT" or hybrid["assignment"] in witnesses),
                hybrid_ms=round(proposal_ms + (time.monotonic() - start) * 1000, 3),
                hybrid_search_used=hybrid["symbolic_search_used"],
            )
        rows.append(row)

    def summary(name):
        return {
            "correct": sum(r[name + "_correct"] for r in rows),
            "accuracy": sum(r[name + "_correct"] for r in rows) / len(rows),
            "unknown": sum(r[name] == "UNKNOWN" for r in rows),
            "total_ms": round(sum(r[name + "_ms"] for r in rows), 3),
        }

    return {
        "schema": "hybrid_constraint_ablation.v1",
        "scope": "synthetic_public_fixtures",
        "sample_count": len(rows),
        "max_nodes": max_nodes,
        "symbolic_only": summary("symbolic"),
        "neural_only": summary("neural") if gateway is not None else None,
        "hybrid": summary("hybrid") if gateway is not None else None,
        "model_source": "caller_supplied_gateway" if gateway is not None else "not_measured",
        "independent_external_validation": False,
        "production_verified": False,
        "rows": rows,
    }


def run_live(*, limit=4, max_nodes=3):
    """Explicit isolated-host qualification; no operational ledger or cloud calls."""
    if type(limit) is not int or not 1 <= limit <= 12:
        raise ValueError("live qualification limit must be 1–12")
    if type(max_nodes) is not int or not 1 <= max_nodes <= 10000:
        raise ValueError("invalid search budget")
    if (
        os.getenv("ORQEVIA_LOCAL_ONLY") != "1"
        or os.getenv("ORQEVIA_INDEPENDENT_AI") != "1"
        or os.getenv("ORQEVIA_CHINA_CLOUD", "0") != "0"
        or os.getenv("ORQEVIA_BENCHMARK_ISOLATED_HOST") != "1"
    ):
        raise PermissionError("Explicit isolated local qualification required")

    from app.compute_ledger import ComputeLedger
    from app.compute_profile import generation_options, load_compute_profile, verify_runtime_identity
    from app.local_inference_policy import validate_local_runtime
    from app.model_gateway import ModelGateway
    from app.settings import PrimeSettings

    settings = PrimeSettings.from_env()
    if settings.ollama_base_url != "http://127.0.0.1:11434":
        raise PermissionError("Qualification requires literal loopback Ollama")
    validate_local_runtime(settings.ollama_base_url, settings.required_models)
    profile = load_compute_profile()
    if (
        not profile
        or settings.fast_model not in profile["models"]
        or settings.context_tokens > min(profile["context_tokens"], 8192)
        or settings.max_output_tokens > min(profile["output_limit"], 512)
        or generation_options()
    ):
        raise PermissionError("Measured model and bounded generation configuration required")
    verify_runtime_identity(profile, settings.ollama_base_url)
    with tempfile.TemporaryDirectory(prefix="orqevia-hybrid-benchmark-") as directory:
        ledger = ComputeLedger(str(Path(directory) / "compute.sqlite3"))
        gateway = ModelGateway(ledger=ledger, settings=settings)
        report = evaluate(gateway, limit=limit, max_nodes=max_nodes)
        events = ledger.recent(limit=12)
        report["compute"] = [
            {key: row[key] for key in ("provider", "model", "latency_ms", "input_units", "output_units", "success")}
            for row in events
        ]
        report["model_source"] = "isolated_local_gateway_requested"
        report["model_digest"] = profile["models"][settings.fast_model]["digest"]
        report["runtime_version"] = profile["runtime_version"]
        report["model_calls_recorded"] = len(events)
        report["model_successes_recorded"] = sum(row["success"] for row in events)
        return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=4, choices=range(1, 28))
    parser.add_argument("--max-nodes", type=int, default=3)
    parser.add_argument("--live-local", action="store_true")
    args = parser.parse_args()
    report = (
        run_live(limit=args.limit, max_nodes=args.max_nodes)
        if args.live_local
        else evaluate(limit=args.limit, max_nodes=args.max_nodes)
    )
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
