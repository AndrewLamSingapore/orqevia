"""Bounded neural proposals with deterministic verification of integer constraints.

Opt-in advisory path using the existing local model gateway and constraint engine.
A model may propose a witness, never certify UNSAT or grant authority.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from .engines import run_engine


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def normalize_problem(problem: dict[str, Any]) -> dict[str, Any]:
    """Limit the supported fragment and reject malformed inputs before inference."""
    if type(problem) is not dict or set(problem) != {"variables", "domains", "constraints"}:
        raise ValueError("invalid problem fields")
    variables, domains, constraints = (problem[k] for k in ("variables", "domains", "constraints"))
    if (
        type(variables) is not list
        or not 1 <= len(variables) <= 16
        or any(type(v) is not str or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,31}", v) for v in variables)
        or len(set(variables)) != len(variables)
    ):
        raise ValueError("invalid variables")
    if type(domains) is not dict or set(domains) != set(variables):
        raise ValueError("invalid domains")
    for values in domains.values():
        if (
            type(values) is not list
            or len(values) > 32
            or any(type(v) is not int or abs(v) > 1000000 for v in values)
            or len(set(values)) != len(values)
        ):
            raise ValueError("invalid integer domain")
    if type(constraints) is not list or len(constraints) > 32:
        raise ValueError("invalid constraints")
    for item in constraints:
        if type(item) is not dict or set(item) != {"type", "vars"}:
            raise ValueError("invalid constraint fields")
        op, refs = item["type"], item["vars"]
        if (
            op not in ("eq", "neq", "lt")
            or type(refs) is not list
            or len(refs) < 2
            or any(type(v) is not str or v not in variables for v in refs)
            or len(set(refs)) != len(refs)
            or (op == "lt" and len(refs) != 2)
        ):
            raise ValueError("invalid constraint")
    normalized = json.loads(json.dumps(problem, allow_nan=False))
    if len(json.dumps(normalized)) > 8192:
        raise ValueError("problem exceeds input budget")
    return normalized


def _witness(problem, assignment):
    if type(assignment) is not dict or set(assignment) != set(problem["variables"]):
        return False
    if any(type(assignment[v]) is not int or assignment[v] not in problem["domains"][v] for v in problem["variables"]):
        return False
    for c in problem["constraints"]:
        values = [assignment[v] for v in c["vars"]]
        if c["type"] == "eq" and any(a != b for a, b in zip(values, values[1:])):
            return False
        if c["type"] == "neq" and any(a == b for i, a in enumerate(values) for b in values[i + 1 :]):
            return False
        if c["type"] == "lt" and not values[0] < values[1]:
            return False
    return True


def propose(problem, *, gateway, task_id: str) -> dict[str, Any]:
    problem = normalize_problem(problem)
    serialized = json.dumps(problem, sort_keys=True, separators=(",", ":"))
    prompt = (
        "Find a satisfying assignment for the following integer constraint problem. "
        "eq means all equal, neq means all different, lt means strictly increasing. "
        'Return only JSON with exactly one key "assignment": an object mapping all variables '
        "to integers, or null if you cannot find a witness. Never claim proof of impossibility.\n" + serialized
    )
    try:
        response = gateway.local(prompt=prompt, task_id=task_id, stage="hybrid_constraint_proposal", timeout=20.0)
        raw = response.text
        if type(raw) is not str or len(raw) > 4096:
            raise ValueError("invalid model response size")
        obj = json.loads(raw, object_pairs_hook=_unique_object)
        if type(obj) is not dict or set(obj) != {"assignment"}:
            raise ValueError("invalid model response schema")
        assignment = obj["assignment"]
        if assignment is not None and type(assignment) is not dict:
            raise ValueError("invalid assignment schema")
        return {
            "status": "proposed" if assignment is not None else "abstained",
            "assignment": assignment,
            "response_sha256": hashlib.sha256(raw.encode()).hexdigest(),
        }
    except Exception as exc:
        return {"status": "failed", "assignment": None, "reason": type(exc).__name__}


def _symbolic_result(problem, max_nodes: int) -> dict[str, Any]:
    symbolic = run_engine("reasoning.constraint", {**problem, "max_nodes": max_nodes})
    satisfiable = symbolic.conclusion["satisfiable"]
    witness = symbolic.conclusion["assignment"]
    if symbolic.ok and satisfiable is True and _witness(problem, witness):
        status, verification = "SAT", "deterministic_witness"
    elif symbolic.ok and satisfiable is False:
        status, verification = "UNSAT", "bounded_search_completed"
    else:
        status, verification = "UNKNOWN", "not_established"
    return {
        "status": status,
        "assignment": witness if status == "SAT" else None,
        "verification": verification,
        "symbolic_search_used": True,
        "trace": list(symbolic.trace),
    }


def solve(
    problem, *, gateway=None, task_id: str, agent_permissions: set[str], max_nodes: int = 10000, proposal=None
) -> dict[str, Any]:
    """Search deterministically first; request one local witness only if unresolved.

    Precomputed proposals retain the proposal-first research comparator. They
    are untrusted and receive exactly the same witness checks. A gateway never
    certifies UNSAT, and the symbolic node budget is spent at most once.
    """
    if "reason.advisory" not in agent_permissions:
        raise PermissionError("advisory reasoning permission required")
    if type(max_nodes) is not int or not 1 <= max_nodes <= 10000:
        raise ValueError("invalid search budget")
    problem = normalize_problem(problem)
    if gateway is not None and proposal is not None:
        raise ValueError("provide either gateway or precomputed proposal")
    if proposal is not None and type(proposal) is not dict:
        raise ValueError("invalid proposal")

    symbolic = None
    if gateway is not None:
        symbolic = _symbolic_result(problem, max_nodes)
        if symbolic["status"] != "UNKNOWN":
            return {
                "proposal_status": "not_requested",
                "proposal_witness_valid": False,
                "grants_authority": False,
                "production_verified": False,
                **symbolic,
            }
        proposal = propose(problem, gateway=gateway, task_id=task_id)

    proposal = proposal or {}
    assignment = proposal.get("assignment")
    valid = proposal.get("status") == "proposed" and _witness(problem, assignment)
    result = {
        "proposal_status": proposal.get("status", "not_requested"),
        "proposal_witness_valid": valid,
        "grants_authority": False,
        "production_verified": False,
    }
    if valid:
        return {
            **result,
            **(symbolic or {}),
            "status": "SAT",
            "assignment": dict(assignment),
            "verification": "deterministic_witness",
            "symbolic_search_used": symbolic is not None,
        }
    if symbolic is None:
        symbolic = _symbolic_result(problem, max_nodes)
    return {**result, **symbolic}
