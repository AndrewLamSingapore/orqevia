"""Fixture-only checks; no live model invocation or production claims."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.hyper_inference.hybrid_constraints import propose, solve
from app.hyper_inference.router import AdaptiveInferenceRouter


PROBLEM = {
    "variables": ["x", "y"],
    "domains": {"x": [0, 1], "y": [0, 1]},
    "constraints": [{"type": "lt", "vars": ["x", "y"]}],
}
PERMISSIONS = {"reason.advisory"}


def gateway(raw):
    result = Mock()
    result.local.return_value = SimpleNamespace(text=raw)
    return result


def test_router_accepts_only_verified_neural_witness():
    model = gateway('{"assignment":{"x":0,"y":1}}')
    result = AdaptiveInferenceRouter().solve_constraints(
        PROBLEM, task_id="fixture", agent_permissions=PERMISSIONS, gateway=model, max_nodes=1
    )
    assert result["status"] == "SAT"
    assert result["verification"] == "deterministic_witness"
    assert result["assignment"] == {"x": 0, "y": 1}
    assert not result["symbolic_search_used"]
    assert not result["grants_authority"]
    assert not result["production_verified"]
    assert model.local.call_count == 1


@pytest.mark.parametrize(
    "raw",
    [
        '{"assignment":{"x":1,"y":0}}',
        '{"assignment":{"x":false,"y":1}}',
        '{"assignment":{"x":0,"x":1,"y":1}}',
        '{"assignment":{"x":0,"y":1},"authority":true}',
        '{"assignment":{"x":0,"y":2}}',
        '{"assignment":null}',
        '{"status":"UNSAT"}',
        "not JSON",
    ],
)
def test_invalid_proposal_cannot_bypass_symbolic_search(raw):
    result = solve(PROBLEM, task_id="fixture", agent_permissions=PERMISSIONS, gateway=gateway(raw), max_nodes=1)
    assert result["status"] == "UNKNOWN"
    assert result["assignment"] is None
    assert result["symbolic_search_used"]
    assert not result["proposal_witness_valid"]


def test_invalid_proposal_recovers_with_symbolic_witness():
    result = solve(PROBLEM, task_id="fixture", agent_permissions=PERMISSIONS, gateway=gateway('{"assignment":null}'))
    assert result["status"] == "SAT"
    assert result["symbolic_search_used"]


def test_model_abstention_is_not_unsat_but_completed_search_can_be():
    problem = {**PROBLEM, "domains": {"x": [1], "y": [0]}}
    result = solve(problem, task_id="fixture", agent_permissions=PERMISSIONS, gateway=gateway('{"assignment":null}'))
    assert result["status"] == "UNSAT"
    assert result["verification"] == "bounded_search_completed"


def test_permission_and_schema_fail_before_model_call():
    model = gateway("{}")
    with pytest.raises(PermissionError):
        solve(PROBLEM, task_id="fixture", agent_permissions=set(), gateway=model)
    with pytest.raises(ValueError):
        solve(
            {**PROBLEM, "domains": {"x": [True], "y": [0]}},
            task_id="fixture",
            agent_permissions=PERMISSIONS,
            gateway=model,
        )
    model.local.assert_not_called()


def test_model_failure_is_scoped_and_fallback_still_works():
    model = gateway("{}")
    model.local.side_effect = RuntimeError("private endpoint detail")
    result = solve(PROBLEM, task_id="fixture", agent_permissions=PERMISSIONS, gateway=model)
    assert result["status"] == "SAT"
    assert result["proposal_status"] == "failed"
    assert "private endpoint detail" not in json.dumps(result)


def test_proposal_contains_digest_not_raw_response():
    result = propose(PROBLEM, gateway=gateway('{"assignment":null}'), task_id="fixture")
    assert result["status"] == "abstained"
    assert len(result["response_sha256"]) == 64


def test_ablation_without_gateway_never_invents_neural_measurements():
    from scripts.evaluate_hybrid_constraints import evaluate

    report = evaluate(limit=27)
    assert report["sample_count"] == 27
    assert report["neural_only"] is None and report["hybrid"] is None
    assert report["symbolic_only"]["correct"] <= 27
    assert not report["production_verified"]


def test_paired_ablation_uses_one_model_call_per_case():
    from scripts.evaluate_hybrid_constraints import evaluate

    model = gateway('{"assignment":{"x":0,"y":0}}')
    report = evaluate(model, limit=3)
    assert model.local.call_count == 3
    assert report["neural_only"]["correct"] == 1
    assert report["hybrid"]["correct"] == 3
    assert report["model_source"] == "caller_supplied_gateway"
    assert not report["independent_external_validation"]
