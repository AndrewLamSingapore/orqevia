"""Malformed model JSON must return a verdict without escaping the reviewers."""

from functools import partial
import json

import pytest

from app import (
    agent_cert_a17_boundary,
    agent_cert_boundary,
    agent_cert_cost,
    agent_cert_data_quality,
    agent_cert_numeric,
    agent_cert_portfolio,
    agent_cert_rates,
    agent_cert_release,
    agent_cert_risk,
    agent_cert_role_g1,
    agent_cert_role_group_two,
    agent_cert_weighted,
)


REVIEWERS = [
    agent_cert_a17_boundary.review_a17_boundary_json,
    agent_cert_boundary.review_zero_boundary_json,
    partial(agent_cert_cost.review_cost_json, {"fixed_cost": 100, "variable_cost_per_unit": 3, "volume": 20}),
    partial(agent_cert_data_quality.review_data_quality_json, [{"id": 1, "amount": 2}]),
    partial(
        agent_cert_numeric.review_priority_json,
        {"capacity_days": 3, "alpha_days": 3, "alpha_total_points": 12, "beta_days": 2, "beta_total_points": 10},
    ),
    partial(
        agent_cert_portfolio.review_portfolio_json,
        {"available_slots": 1, "p_slots": 1, "q_slots": 1, "p_expected_value": 8, "q_expected_value": 5},
    ),
    partial(
        agent_cert_rates.review_rate_json,
        {"week1_failures": 10, "week1_requests": 100, "week2_failures": 15, "week2_requests": 300},
    ),
    partial(
        agent_cert_release.review_release_json,
        {
            "source_revision": "candidate",
            "historical_deployment_revision": "previous",
            "source_tests_pass": True,
            "current_runtime_receipt_present": False,
        },
    ),
    partial(agent_cert_risk.review_risk_json, {"a_likelihood": 2, "a_impact": 5, "b_likelihood": 4, "b_impact": 2}),
    partial(agent_cert_role_g1.review_role_json, "a02", agent_cert_role_g1.SOURCES["a02"]),
    partial(agent_cert_role_group_two.review_role_json, "a19"),
    partial(
        agent_cert_weighted.review_weighted_json,
        {
            "reliability_weight": 2,
            "speed_weight": 1,
            "a_reliability": 4,
            "a_speed": 2,
            "b_reliability": 2,
            "b_speed": 4,
        },
    ),
]


@pytest.mark.parametrize("review", REVIEWERS)
@pytest.mark.parametrize(
    "response",
    [
        "[" * 1800 + "0" + "]" * 1800,
        r'{"a": 1, "\u0061": 2}',
        '{"nested": {"a": 1, "a": 2}}',
    ],
    ids=["excessive-nesting", "decoded-duplicate", "nested-duplicate"],
)
def test_malformed_json_returns_rejection(review, response):
    passed, errors = review(response)
    assert not passed
    assert errors in {("not_strict_json",), ("field_contract_mismatch",)}


@pytest.mark.parametrize("review", REVIEWERS)
def test_parser_recursion_error_returns_rejection(review, monkeypatch):
    def exhausted_parser(*args, **kwargs):
        raise RecursionError("parser recursion exhausted")

    monkeypatch.setattr(json, "loads", exhausted_parser)
    assert review("{}") == (False, ("not_strict_json",))


def test_cross_review_rejects_parser_recursion_error(monkeypatch):
    subject = json.dumps(agent_cert_a17_boundary._EXPECTED)
    response = '{"verdict":"PASS","failed_fields":[],"tests_executed":false}'
    original = json.loads

    def exhausted_cross_review(raw, **kwargs):
        if raw == response:
            raise RecursionError("parser recursion exhausted")
        return original(raw, **kwargs)

    monkeypatch.setattr(json, "loads", exhausted_cross_review)
    assert agent_cert_a17_boundary.review_a17_cross_review_json(subject, response) == (
        False,
        ("review_not_strict_json",),
    )
