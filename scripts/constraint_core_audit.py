"""Independent bounded audit of small integer constraint contradictions.

Offline qualification only; never a dispatcher, runtime authority or replacement
for the existing symbolic engine. Reuses the owning typed predicate contract.
"""
from itertools import product
from math import prod

from app.hyper_inference.constraint_contract import (
    validate_integer_problem, verify_integer_assignment,
)


def audit_core(problem, *, max_evaluations=10000):
    """Exhaustively audit a bounded fragment and optionally shrink an UNSAT core.

    Each complete assignment check consumes one shared evaluation. Only completed
    enumeration establishes UNSAT. An incomplete deletion pass cannot establish
    deletion minimality. This is not a minimum-cardinality core search.
    """
    if type(max_evaluations) is not int or not 1 <= max_evaluations <= 10000:
        raise ValueError("Invalid audit evaluation budget")
    p = validate_integer_problem(problem)
    if len(p["variables"]) > 16 or len(p["constraints"]) > 32:
        raise ValueError("Outside small audit fragment")
    budget = min(max_evaluations, p["max_nodes"])
    variables = p["variables"]
    domains = [p["domains"][v] for v in variables]
    cardinality = prod(map(len, domains))
    evaluated = 0

    def check(indices):
        nonlocal evaluated
        subproblem = {**p, "constraints": [p["constraints"][i] for i in indices]}
        for values in product(*domains):
            if evaluated == budget:
                return "UNKNOWN", None
            evaluated += 1
            assignment = dict(zip(variables, values))
            valid, _ = verify_integer_assignment(subproblem, assignment)
            if valid:
                return "SAT", assignment
        return "UNSAT", None

    core = list(range(len(p["constraints"])))
    status, witness = check(core)
    minimal = False
    if status == "UNSAT":
        minimal = True
        for index in list(core):
            trial = [i for i in core if i != index]
            outcome, _ = check(trial)
            if outcome == "UNKNOWN":
                minimal = False
                break
            if outcome == "UNSAT":
                core = trial
    return {
        "schema": "constraint_core_audit.v1",
        "status": status,
        "assignment": witness,
        "core_indices": core if status == "UNSAT" else None,
        "deletion_minimal": minimal,
        "domain_cardinality": cardinality,
        "evaluations": evaluated,
        "evaluation_budget": budget,
        "external_truth_verified": False,
        "grants_authority": False,
        "production_verified": False,
        "limitations": "Bounded exhaustive typed-predicate audit only; "
                       "core indices refer to the supplied constraint order. "
                       "No minimum-cardinality, external truth or runtime claim.",
    }
