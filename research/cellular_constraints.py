"""Offline graph-cellular constraint propagation ablation; never a runtime router.

Cells hold finite integer domains. Each directed edge applies a local,
monotone reduction using only its source and target domains. Compare
synchronous cellular rounds, conventional event-driven propagation and the
existing ORQEVIA solver alone. No model, network, credential or host calls.
Run: python -B -m research.cellular_constraints
"""
from __future__ import annotations

from collections import defaultdict, deque
from hashlib import sha256
from itertools import combinations, product
import json
import math
from pathlib import Path
import platform
import random
import statistics
import subprocess
import time
import tracemalloc

from app.hyper_inference.hybrid_constraints import normalize_problem, solve
from scripts.evaluate_hybrid_constraints import cases as existing_cases

SEEDS = (301, 907, 2027)
METHODS = ("existing", "cellular_rounds", "worklist")
BUDGETS = (16, 10000)
REPETITIONS = 5
ARC_BUDGET = 50000


def _arcs(problem):
    """N-ary equality and all-different are equivalent to pairwise relations."""
    arcs = set()
    for constraint in problem["constraints"]:
        op = constraint["type"]
        for left, right in combinations(constraint["vars"], 2):
            arcs.add((left, right, op))
            arcs.add((right, left, "gt" if op == "lt" else op))
    return tuple(sorted(arcs))


def _restrict(target, source, op):
    if not source:
        return ()
    if op == "eq":
        return tuple(value for value in target if value in source)
    if op == "neq":
        return tuple(value for value in target if value != source[0]) if len(source) == 1 else target
    if op == "lt":
        bound = max(source)
        return tuple(value for value in target if value < bound)
    if op == "gt":
        bound = min(source)
        return tuple(value for value in target if value > bound)
    raise ValueError("unsupported edge")


def propagate(problem, method, *, arc_budget=ARC_BUDGET):
    """Research-only sound pruning; a spent budget is not a proof.

    Both modes remove only unsupported values and preserve input domain order.
    The synchronous cellular mode uses immutable previous-round states.
    The worklist is an optimized conventional comparator using the same rule.
    """
    if method not in METHODS[1:] or type(arc_budget) is not int or not 1 <= arc_budget <= ARC_BUDGET:
        raise ValueError("invalid propagation method or budget")
    normalized = normalize_problem(problem)
    arcs = _arcs(normalized)
    state = {key: tuple(values) for key, values in normalized["domains"].items()}
    initial = sum(map(len, state.values()))
    visits = rounds = 0
    converged = not arcs
    if method == "cellular_rounds":
        while arcs and visits + len(arcs) <= arc_budget:
            previous = state
            state = previous.copy()
            for target, source, op in arcs:
                state[target] = _restrict(state[target], previous[source], op)
            visits += len(arcs)
            rounds += 1
            if state == previous:
                converged = True
                break
    else:
        dependants = defaultdict(list)
        for arc in arcs:
            dependants[arc[1]].append(arc)
        pending = deque(arcs)
        queued = set(arcs)
        while pending and visits < arc_budget:
            arc = pending.popleft()
            queued.remove(arc)
            target, source, op = arc
            reduced = _restrict(state[target], state[source], op)
            visits += 1
            if reduced != state[target]:
                state[target] = reduced
                for next_arc in dependants[target]:
                    if next_arc not in queued:
                        pending.append(next_arc)
                        queued.add(next_arc)
        converged = not pending
    normalized["domains"] = {key: list(values) for key, values in state.items()}
    return normalized, {
        "arc_visits": visits, "rounds": rounds,
        "removed_values": initial - sum(map(len, state.values())),
        "converged": converged,
    }


def valid_witness(problem, assignment):
    """Independent witness check on ORIGINAL admissible domains and constraints."""
    if type(assignment) is not dict or set(assignment) != set(problem["variables"]):
        return False
    for key, value in assignment.items():
        if type(value) is not int or value not in problem["domains"][key]:
            return False
    for constraint in problem["constraints"]:
        values = [assignment[var] for var in constraint["vars"]]
        op = constraint["type"]
        if op == "eq" and any(v != values[0] for v in values):
            return False
        if op == "neq" and len(values) != len(set(values)):
            return False
        if op == "lt" and not values[0] < values[1]:
            return False
    return True


def oracle(problem):
    """Exhaustive, separately implemented truth oracle; only small fixtures."""
    ordered = problem["variables"]
    return [dict(zip(ordered, values, strict=True))
            for values in product(*(problem["domains"][key] for key in ordered))
            if valid_witness(problem, dict(zip(ordered, values, strict=True)))]


def solve_variant(problem, method, budget, *, arc_budget=ARC_BUDGET):
    if method not in METHODS:
        raise ValueError("unknown benchmark method")
    if method == "existing":
        reduced, metrics = problem, {"arc_visits": 0, "rounds": 0, "removed_values": 0, "converged": True}
    else:
        reduced, metrics = propagate(problem, method, arc_budget=arc_budget)
    answer = solve(reduced, task_id="offline-cellular", agent_permissions={"reason.advisory"}, max_nodes=budget)
    if answer["status"] == "SAT" and not valid_witness(problem, answer["assignment"]):
        raise AssertionError("candidate returned an invalid original-problem witness")
    if answer["grants_authority"] or answer["production_verified"]:
        raise AssertionError("unexpected authority or deployment claim")
    visits = next((int(item.split("=")[1]) for item in answer["trace"] if item.startswith("visited=")), 0)
    return answer, {**metrics, "search_nodes": visits}


def fixtures():
    for key, problem in existing_cases():
        yield "pair", "pair-" + key, problem
    for seed in SEEDS:
        rng = random.Random(seed)
        for index in range(12):
            for family in ("equality_chain", "ordered_chain", "colour_cycle", "all_different", "mixed"):
                n = {"equality_chain": 6, "ordered_chain": 5,
                     "colour_cycle": 5 + index % 2, "all_different": 4 + index % 2,
                     "mixed": 4 + index % 3}[family]
                variables = [f"x{i}" for i in range(n)]
                domains = {key: list(range(4)) for key in variables}
                edges = list(zip(variables, variables[1:]))
                if family == "equality_chain":
                    constraints = [{"type": "eq", "vars": list(edge)} for edge in edges]
                    domains[variables[-1]] = [rng.randrange(4)]
                    if index % 3 == 0:
                        domains[variables[0]] = [(domains[variables[-1]][0] + 1) % 4]
                elif family == "ordered_chain":
                    constraints = [{"type": "lt", "vars": list(edge)} for edge in edges]
                    domains = {key: list(range(5 if index % 3 else 4)) for key in variables}
                elif family == "colour_cycle":
                    constraints = [{"type": "neq", "vars": list(edge)} for edge in edges + [(variables[-1], variables[0])]]
                    domains = {key: [0, 1] for key in variables}
                    if index % 4 == 0:
                        domains[variables[-1]].append(2)
                elif family == "all_different":
                    constraints = [{"type": "neq", "vars": variables.copy()}]
                    if index % 3 == 0:
                        domains[variables[-1]] = [0]
                    elif index % 3 == 1:
                        domains = {key: list(range(n)) for key in variables}
                else:
                    constraints = [{"type": rng.choice(("eq", "neq", "lt")), "vars": rng.sample(variables, 2)}
                                   for _ in range(n + 2)]
                    domains = {key: rng.sample(range(4), rng.randrange(1, 5)) for key in variables}
                # Vary input order without changing the constraint semantics.
                for domain in domains.values():
                    rng.shuffle(domain)
                rng.shuffle(constraints)
                yield family, f"{seed}-{index}-{family}", {
                    "variables": variables, "domains": domains, "constraints": constraints,
                }


def _timing(values):
    ordered = sorted(values)
    return {"p50_us": round(statistics.median(ordered) / 1000, 3),
            "p95_us": round(ordered[math.ceil(.95 * len(ordered)) - 1] / 1000, 3)}


def _summary(rows):
    return {"samples": len(rows), "definite_correct": sum(row["correct"] for row in rows),
            "unknown": sum(row["status"] == "UNKNOWN" for row in rows),
            "false_definite": sum(row["status"] != "UNKNOWN" and not row["correct"] for row in rows),
            "search_nodes": sum(row["search_nodes"] for row in rows),
            "arc_visits": sum(row["arc_visits"] for row in rows),
            "cpu": _timing([row["cpu_ns"] for row in rows]),
            "wall": _timing([row["wall_ns"] for row in rows])}


def evaluate():
    entries = list(fixtures())
    truth = {key: oracle(problem) for _, key, problem in entries}
    pruning_checks = 0
    for _, key, problem in entries:
        round_state, round_metrics = propagate(problem, "cellular_rounds")
        work_state, work_metrics = propagate(problem, "worklist")
        if not round_metrics["converged"] or not work_metrics["converged"] or round_state != work_state:
            raise AssertionError("propagation did not reach the same fixed point")
        for state in (round_state, work_state):
            if any(any(w[v] not in state["domains"][v] for v in problem["variables"]) for w in truth[key]):
                raise AssertionError("pruning removed an admissible witness")
            pruning_checks += 1
    evaluations = []
    for budget in BUDGETS:
        for repetition in range(REPETITIONS):
            for family, key, problem in entries:
                active = METHODS[repetition % len(METHODS):] + METHODS[:repetition % len(METHODS)]
                for method in active:
                    start_cpu = time.process_time_ns()
                    start_wall = time.perf_counter_ns()
                    answer, metrics = solve_variant(problem, method, budget)
                    wall = time.perf_counter_ns() - start_wall
                    cpu = time.process_time_ns() - start_cpu
                    expected = "SAT" if truth[key] else "UNSAT"
                    correct = answer["status"] == expected
                    evaluations.append({"budget": budget, "repeat": repetition, "family": family, "id": key,
                                        "method": method, "status": answer["status"], "correct": correct,
                                        "cpu_ns": cpu, "wall_ns": wall, **metrics})
    summary = {
        str(budget): {
            method: _summary([row for row in evaluations if row["budget"] == budget and row["method"] == method])
            for method in METHODS
        } for budget in BUDGETS
    }
    by_family = {
        family: {str(budget): {
            method: _summary([row for row in evaluations if row["family"] == family
                              and row["budget"] == budget and row["method"] == method])
            for method in METHODS
        } for budget in BUDGETS} for family in sorted({family for family, _, _ in entries})
    }
    memory = {}
    # Separate memory samples: tracer overhead is excluded from timed runs.
    sample = [next(item for item in entries if item[0] == family) for family in by_family]
    for method in METHODS:
        peaks = []
        for _, _, problem in sample:
            tracemalloc.start()
            try:
                solve_variant(problem, method, BUDGETS[-1])
                peaks.append(tracemalloc.get_traced_memory()[1])
            finally:
                tracemalloc.stop()
        memory[method] = {"sample_count": len(peaks), "max_traced_bytes": max(peaks)}
    low, high = summary[str(BUDGETS[0])], summary[str(BUDGETS[-1])]
    candidate, existing, conventional = (high[method] for method in ("cellular_rounds", "existing", "worklist"))
    # Prespecified gates, fixed before execution: no error, complete coverage,
    # improved constrained-budget coverage, and CPU non-regression.
    gates = {
        "no_false_definite_and_witness_preservation": all(
            row["false_definite"] == 0 for group in summary.values() for row in group.values()),
        "full_budget_oracle_coverage": all(row["definite_correct"] == row["samples"] for row in high.values()),
        "low_budget_coverage_gain_at_least_10_percentage_points": (
            low["cellular_rounds"]["definite_correct"] - low["existing"]["definite_correct"]
            >= .1 * low["existing"]["samples"]),
        "full_budget_p95_cpu_within_10_percent_of_existing": (
            candidate["cpu"]["p95_us"] <= 1.1 * existing["cpu"]["p95_us"]),
        "full_budget_p95_cpu_within_10_percent_of_worklist": (
            candidate["cpu"]["p95_us"] <= 1.1 * conventional["cpu"]["p95_us"]),
    }
    return {
        "schema": "orqevia.cellular_constraint_ablation.v1",
        "source_base": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "harness_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "python": platform.python_version(), "platform": platform.platform(),
        "seeds": SEEDS, "repetitions": REPETITIONS, "arc_budget": ARC_BUDGET,
        "fixtures": len(entries),
        "unique_serialized_inputs": len({json.dumps(problem, sort_keys=True) for _, _, problem in entries}),
        "fixture_family_counts": {family: sum(row[0] == family for row in entries) for family in by_family},
        "oracle_sat_fixtures": sum(bool(witnesses) for witnesses in truth.values()),
        "witness_preservation_checks": pruning_checks,
        "timed_solver_evaluations": len(evaluations), "results": summary, "by_family": by_family,
        "memory": memory, "gates": gates, "acceptance": "RESEARCH_ONLY" if all(gates.values()) else "HOLD",
        "real_model_calls": 0, "network_calls": 0, "production_verified": False,
        "limitations": ["Authored synthetic finite-integer fixtures, not independent held-out semantic evaluation.",
                        "Repeats and input-order permutations are not independent cases.",
                        "Search budget counts solver nodes; propagation work is separately counted and timed.",
                        "Traced Python allocations on one fixture per family are not total process RSS.",
                        "No deployment, provider, general intelligence or end-to-end product claims."],
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, allow_nan=False))
