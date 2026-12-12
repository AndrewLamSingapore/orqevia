"""End-to-end typed constraint routing and independent predicate checks."""

from unittest.mock import patch

import pytest

from app.hyper_inference.router import AdaptiveInferenceRouter


def problem():
    return {
        "variables": ["x", "y"],
        "domains": {"x": [1, 2], "y": [1, 2]},
        "constraints": [{"vars": ["x", "y"], "type": "lt"}],
    }


def route(**kwargs):
    router = AdaptiveInferenceRouter()
    with (
        patch.object(router.model_proxy, "route", side_effect=AssertionError("no model dispatch")),
        patch.object(router.tool_proxy, "discover", side_effect=AssertionError("no tool dispatch")),
    ):
        return router.route(objective="assign values", agent_id="a01", **kwargs)


def test_generated_assignment_verified_through_actual_router():
    result = route(constraint_problem=problem())
    assert result.conclusion["verified"] is True
    assert result.conclusion["best_result"] == {"assignment": {"x": 1, "y": 2}}
    assert result.verification["external_truth_verified"] is False
    assert result.channels_selected == ("channel.direct", "channel.verifier-guided")
    assert result.conclusion["confidence"] == 0.0
    assert result.receipts == ()
    assert not result.executed_external_action


@pytest.mark.parametrize(
    "assignment, expected",
    [({"x": 1, "y": 2}, True), ({"x": 2, "y": 1}, False), ({"x": 0, "y": 2}, False)],
)
def test_exact_candidate_checked_without_search(assignment, expected):
    with patch("app.hyper_inference.channels.run_engine", side_effect=AssertionError("no search")):
        result = route(constraint_problem=problem(), candidate_assignment=assignment)
    assert result.conclusion["verified"] is expected
    assert result.conclusion["best_result"] == {"assignment": assignment}
    assert result.escalation["required"] is not expected


def test_budget_exhaustion_never_verifies():
    result = route(constraint_problem={**problem(), "max_nodes": 1})
    assert result.conclusion["verified"] is False
    assert result.conclusion["best_result"] == {}
    assert result.escalation["required"] is True


def test_unsatisfiable_problem_never_claims_assignment_verified():
    value = problem()
    value["domains"] = {"x": [2], "y": [1]}
    result = route(constraint_problem=value)
    assert result.conclusion["verified"] is False
    assert result.channel_results[0]["result"]["satisfiable"] is False


@pytest.mark.parametrize("assignment", [{"x": True, "y": 2}, {"x": 1}, {"x": 1.0, "y": 2}])
def test_malformed_assignment_rejected(assignment):
    with pytest.raises(ValueError):
        route(constraint_problem=problem(), candidate_assignment=assignment)


def test_malformed_problem_and_mixed_mode_rejected():
    value = problem()
    value["domains"]["x"] = [True]
    with pytest.raises(ValueError):
        route(constraint_problem=value)
    with pytest.raises(ValueError):
        route(constraint_problem=problem(), evidence=[{"text": "unrelated"}])
    with pytest.raises(ValueError):
        route(candidate_assignment={"x": 1, "y": 2})
