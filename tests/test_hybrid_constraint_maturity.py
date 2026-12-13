"""Fixture-only checks; no live model invocation or production claims."""

import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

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
    assert result["symbolic_search_used"]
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


def test_completed_symbolic_witness_skips_gateway():
    model = gateway('{"assignment":null}')
    result = solve(PROBLEM, task_id="fixture", agent_permissions=PERMISSIONS, gateway=model)
    assert result["status"] == "SAT"
    assert result["symbolic_search_used"]
    assert result["proposal_status"] == "not_requested"
    model.local.assert_not_called()


def test_completed_unsat_skips_gateway():
    problem = {**PROBLEM, "domains": {"x": [1], "y": [0]}}
    model = gateway('{"assignment":null}')
    result = solve(problem, task_id="fixture", agent_permissions=PERMISSIONS, gateway=model)
    assert result["status"] == "UNSAT"
    assert result["verification"] == "bounded_search_completed"
    assert result["proposal_status"] == "not_requested"
    model.local.assert_not_called()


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


def test_model_failure_after_budget_exhaustion_remains_unknown():
    model = gateway("{}")
    model.local.side_effect = RuntimeError("private endpoint detail")
    result = solve(PROBLEM, task_id="fixture", agent_permissions=PERMISSIONS, gateway=model, max_nodes=1)
    assert result["status"] == "UNKNOWN"
    assert result["proposal_status"] == "failed"
    model.local.assert_called_once()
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


def test_gateway_dispatch_parity_and_zero_calls_on_completed_fixtures():
    from scripts.evaluate_hybrid_constraints import cases, oracle

    model = gateway(RuntimeError("must not call"))
    for case_id, problem in cases():
        witnesses = oracle(problem)
        kwargs = {"task_id": case_id, "agent_permissions": PERMISSIONS}
        baseline = solve(problem, **kwargs)
        candidate = solve(problem, gateway=model, **kwargs)
        assert candidate == baseline
        assert candidate["status"] == ("SAT" if witnesses else "UNSAT")
        if witnesses:
            assert candidate["assignment"] in witnesses
    model.local.assert_not_called()


def test_unresolved_search_budget_spent_only_once():
    from app.hyper_inference import hybrid_constraints

    model = gateway('{"assignment":null}')
    with patch.object(hybrid_constraints, "run_engine", wraps=hybrid_constraints.run_engine) as engine:
        result = solve(PROBLEM, task_id="fixture", agent_permissions=PERMISSIONS, gateway=model, max_nodes=1)
    assert result["status"] == "UNKNOWN"
    assert result["symbolic_search_used"]
    engine.assert_called_once()
    model.local.assert_called_once()


def test_precomputed_research_comparator_preserves_proposal_first_path():
    result = solve(
        PROBLEM, task_id="fixture", agent_permissions=PERMISSIONS, max_nodes=1,
        proposal={"status": "proposed", "assignment": {"x": 0, "y": 1}},
    )
    assert result["status"] == "SAT"
    assert result["proposal_witness_valid"]
    assert not result["symbolic_search_used"]
