"""Paired constraint-solving ablation on bounded synthetic fixtures.

Run via python -m scripts.evaluate_hybrid_constraints. Live local model calls
require --live-local; without it, neural and hybrid scores are unmeasured.
"""
from __future__ import annotations

import argparse
from itertools import product
import json
import time

from app.hyper_inference.hybrid_constraints import propose, solve


def cases():
    for i, (left, right) in enumerate(product(([0], [1], [0, 1]), repeat=2)):
        for op in ("eq", "neq", "lt"):
            yield f"{i}-{op}", {
                "variables": ["x", "y"], "domains": {"x": left, "y": right},
                "constraints": [{"type": op, "vars": ["x", "y"]}],
            }


def oracle(problem):
    op = problem["constraints"][0]["type"]
    pairs = product(problem["domains"]["x"], problem["domains"]["y"])
    return [{"x": x, "y": y} for x, y in pairs
            if (x == y if op == "eq" else x != y if op == "neq" else x < y)]


def evaluate(gateway=None, *, limit=4, max_nodes=3):
    if type(limit) is not int or not 1 <= limit <= 27:
        raise ValueError("invalid fixture limit")
    rows = []
    for case_id, problem in list(cases())[:limit]:
        witnesses = oracle(problem)
        expected = "SAT" if witnesses else "UNSAT"
        kwargs = {"task_id": case_id, "agent_permissions": {"reason.advisory"},
                  "max_nodes": max_nodes}
        start = time.monotonic()
        symbolic = solve(problem, **kwargs)
        row = {"id": case_id, "expected": expected, "symbolic": symbolic["status"],
               "symbolic_correct": symbolic["status"] == expected
               and (expected != "SAT" or symbolic["assignment"] in witnesses),
               "symbolic_ms": round((time.monotonic() - start) * 1000, 3)}
        if gateway is not None:
            start = time.monotonic()
            proposal = propose(problem, gateway=gateway, task_id=case_id)
            proposal_ms = (time.monotonic() - start) * 1000
            assignment = proposal.get("assignment")
            neural = "SAT" if proposal["status"] == "proposed" else "UNKNOWN"
            neural_correct = (neural == "SAT" and type(assignment) is dict
                              and all(type(v) is int for v in assignment.values())
                              and assignment in witnesses)
            start = time.monotonic()
            hybrid = solve(problem, proposal=proposal, **kwargs)
            row.update(neural=neural, neural_correct=neural_correct,
                       proposal_status=proposal["status"], neural_ms=round(proposal_ms, 3),
                       hybrid=hybrid["status"],
                       hybrid_correct=hybrid["status"] == expected
                       and (expected != "SAT" or hybrid["assignment"] in witnesses),
                       hybrid_ms=round(proposal_ms + (time.monotonic() - start) * 1000, 3),
                       hybrid_search_used=hybrid["symbolic_search_used"])
        rows.append(row)
    def summary(name):
        return {"correct": sum(r[name + "_correct"] for r in rows),
                "accuracy": sum(r[name + "_correct"] for r in rows) / len(rows),
                "unknown": sum(r[name] == "UNKNOWN" for r in rows),
                "total_ms": round(sum(r[name + "_ms"] for r in rows), 3)}
    return {"schema": "hybrid_constraint_ablation.v1", "scope": "synthetic_public_fixtures",
            "sample_count": len(rows), "max_nodes": max_nodes,
            "symbolic_only": summary("symbolic"),
            "neural_only": summary("neural") if gateway is not None else None,
            "hybrid": summary("hybrid") if gateway is not None else None,
            "model_source": "caller_supplied_gateway" if gateway is not None else "not_measured",
            "independent_external_validation": False, "production_verified": False, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=4, choices=range(1, 28))
    parser.add_argument("--max-nodes", type=int, default=3)
    parser.add_argument("--live-local", action="store_true")
    args = parser.parse_args()
    gateway = None
    if args.live_local:
        from app.local_inference_policy import validate_local_runtime
        from app.model_gateway import ModelGateway
        gateway = ModelGateway()
        validate_local_runtime(gateway.ollama_url, (gateway.local_fast,))
    report = evaluate(gateway, limit=args.limit, max_nodes=args.max_nodes)
    if args.live_local:
        report["model_source"] = "configured_local_gateway_requested"
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
