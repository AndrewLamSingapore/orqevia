"""Bounded integer constraint contract and direct predicate verification.

This verifies only a supplied mathematical assignment, never external truth.
The verifier uses direct predicates rather than the generator's search.
"""

from typing import Any


def _integer(value: Any) -> bool:
    return type(value) is int and abs(value) <= 10**12


def validate_integer_problem(problem: Any) -> dict[str, Any]:
    if not isinstance(problem, dict) or not {"variables", "domains", "constraints"} <= problem.keys():
        raise ValueError("constraint problem requires variables, domains and constraints")
    if problem.keys() - {"variables", "domains", "constraints", "max_nodes"}:
        raise ValueError("unknown constraint problem fields")
    variables = problem["variables"]
    if (
        not isinstance(variables, list)
        or not 1 <= len(variables) <= 64
        or any(not isinstance(v, str) or not 1 <= len(v) <= 64 or not v.strip() for v in variables)
        or len(set(variables)) != len(variables)
    ):
        raise ValueError("invalid constraint variables")
    domains = problem["domains"]
    if not isinstance(domains, dict) or set(domains) != set(variables):
        raise ValueError("constraint domains must match variables")
    for domain in domains.values():
        if (
            not isinstance(domain, list)
            or not 1 <= len(domain) <= 256
            or any(not _integer(value) for value in domain)
            or len(set(domain)) != len(domain)
        ):
            raise ValueError("invalid bounded integer domain")
    constraints = problem["constraints"]
    if not isinstance(constraints, list) or len(constraints) > 256:
        raise ValueError("invalid constraint list")
    for item in constraints:
        if not isinstance(item, dict) or set(item) != {"vars", "type"}:
            raise ValueError("invalid constraint fields")
        refs, op = item["vars"], item["type"]
        if (
            not isinstance(refs, list)
            or not 2 <= len(refs) <= len(variables)
            or any(not isinstance(v, str) or v not in domains for v in refs)
            or len(set(refs)) != len(refs)
            or not isinstance(op, str)
            or op not in {"eq", "neq", "lt"}
            or (op == "lt" and len(refs) != 2)
        ):
            raise ValueError("invalid constraint operation")
    budget = problem.get("max_nodes", 10000)
    if type(budget) is not int or not 1 <= budget <= 10000:
        raise ValueError("invalid constraint search budget")
    return {
        "variables": list(variables),
        "domains": {v: list(domains[v]) for v in variables},
        "constraints": [{"vars": list(c["vars"]), "type": c["type"]} for c in constraints],
        "max_nodes": budget,
    }


def validate_assignment(problem: dict[str, Any], assignment: Any) -> dict[str, int]:
    if (
        not isinstance(assignment, dict)
        or set(assignment) != set(problem["variables"])
        or any(not _integer(value) for value in assignment.values())
    ):
        raise ValueError("assignment must contain one bounded integer per variable")
    return dict(assignment)


def verify_integer_assignment(problem: dict[str, Any], assignment: Any) -> tuple[bool, str]:
    try:
        assignment = validate_assignment(problem, assignment)
    except ValueError:
        return False, "missing_or_invalid_assignment"
    if any(assignment[v] not in problem["domains"][v] for v in problem["variables"]):
        return False, "assignment_outside_domain"
    for item in problem["constraints"]:
        values = [assignment[v] for v in item["vars"]]
        op = item["type"]
        if op == "lt" and not values[0] < values[1]:
            return False, "constraint_violation"
        if op == "eq" and any(value != values[0] for value in values[1:]):
            return False, "constraint_violation"
        if op == "neq" and len(set(values)) != len(values):
            return False, "constraint_violation"
    return True, "assignment_satisfies_constraints"
