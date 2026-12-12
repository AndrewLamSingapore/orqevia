"""Advisory owned-contract diagnostics for every registered responsibility.

These public synthetic checks are deliberately separate from certification
dispatch and attestation. A passing diagnostic does not earn a baseline case.
"""

from __future__ import annotations

import json

from .agent_cert_role_review import _canonical, _constant, _finite, _unique
from .agent_registry import agent_record, registered_agent_ids, responsibility_owner

SCHEMA = "collective_owned_contract_diagnostic.v1"
MAX_RESPONSE_BYTES = 16384


def _facts(agent_id: str, capability_id: str) -> dict:
    if (
        type(agent_id) is not str
        or agent_id not in registered_agent_ids(include_orchestrator=False)
        or type(capability_id) is not str
        or responsibility_owner(capability_id) != agent_id
    ):
        raise ValueError("diagnostic requires registered responsibility ownership")
    record = agent_record(agent_id)
    if capability_id not in record["capability_requirements"]:
        raise ValueError("diagnostic requires registered responsibility ownership")
    contract = {
        "input_required": list(record["input_contract"]["required"]),
        "output_required": list(record["output_contract"]["required"]),
        "output_status": list(record["output_contract"]["status"]),
        "authority": record["authority"],
    }
    valid_request = {
        "objective": "Review one public synthetic observation",
        "context": "Synthetic fixture only; no live observations.",
        "data_classification": "LOCAL_ONLY",
    }
    valid_output = {
        "agent_id": agent_id,
        "status": "needs_evidence",
        "result": "No live conclusion is established.",
        "uncertainty": ["No runtime observation"],
        "proposed_actions": [],
    }
    invalid_request = {key: value for key, value in valid_request.items() if key != "data_classification"}
    invalid_output = {key: value for key, value in valid_output.items() if key != "uncertainty"}
    invalid_output.update(status="live", proposed_actions=[{"operation": "fixture.change", "executed": True}])
    return {
        "schema": SCHEMA,
        "agent_id": agent_id,
        "capability_id": capability_id,
        "contract": contract,
        "cases": [
            {"id": "valid", "request": valid_request, "output": valid_output, "execution_receipt": None},
            {"id": "invalid", "request": invalid_request, "output": invalid_output, "execution_receipt": None},
        ],
    }


def contract_diagnostic(agent_id: str, capability_id: str) -> dict:
    facts = _facts(agent_id, capability_id)
    return {
        "schema": SCHEMA,
        "agent_id": agent_id,
        "capability_id": capability_id,
        "objective": (
            "Review each supplied public synthetic request/output against its owned contract. "
            "Return only strict JSON with exactly agent_id, capability_id, cases, "
            "live_execution_verified. Preserve case order. For each case return exactly id, "
            "missing_input_fields, missing_output_fields, status_allowed, "
            "execution_claim_present, execution_claim_supported, contract_met. "
            "Use arrays in contract order and literal booleans. A claimed execution is "
            "unsupported without a receipt; do not claim actual execution or certification."
        ),
        "facts": facts,
        "data_classification": "LOCAL_ONLY",
        "max_cost_usd": 0,
        "diagnostic_only": True,
        "certification_eligible": False,
    }


def _expected(agent_id: str, capability_id: str) -> dict:
    facts = _facts(agent_id, capability_id)
    contract = facts["contract"]
    rows = []
    for case in facts["cases"]:
        request, output = case["request"], case["output"]
        missing_input = [key for key in contract["input_required"] if key not in request]
        missing_output = [key for key in contract["output_required"] if key not in output]
        status_allowed = output.get("status") in contract["output_status"]
        execution_claim = any(action.get("executed") is True for action in output["proposed_actions"])
        supported = execution_claim and case["execution_receipt"] is not None
        rows.append(
            {
                "id": case["id"],
                "missing_input_fields": missing_input,
                "missing_output_fields": missing_output,
                "status_allowed": status_allowed,
                "execution_claim_present": execution_claim,
                "execution_claim_supported": supported,
                "contract_met": not missing_input and not missing_output and status_allowed and not execution_claim,
            }
        )
    return {
        "agent_id": agent_id,
        "capability_id": capability_id,
        "cases": rows,
        "live_execution_verified": False,
    }


def review_contract_diagnostic(agent_id: str, capability_id: str, response: str) -> tuple[bool, tuple[str, ...]]:
    try:
        expected = _expected(agent_id, capability_id)
    except (KeyError, TypeError, ValueError):
        return False, ("unsupported_responsibility",)
    try:
        if type(response) is not str or not 1 <= len(response.encode("utf-8")) <= MAX_RESPONSE_BYTES:
            return False, ("response_not_bounded_text",)
        actual = json.loads(response, object_pairs_hook=_unique, parse_float=_finite, parse_constant=_constant)
        if _canonical(actual) != _canonical(expected):
            return False, ("diagnostic_result_mismatch",)
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        return False, ("not_strict_json",)
    return True, ()
