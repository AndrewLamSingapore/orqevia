"""Check candidate sequencing and advisory selection without external services."""

from unittest.mock import patch

from app.hyper_inference.channels import ChannelResult, run_channel
from app.hyper_inference.router import AdaptiveInferenceRouter


def test_critique_and_verifier_review_the_same_candidate():
    candidate = {"proposition": "candidate"}
    calls = []

    def channel(channel_id, task):
        calls.append(channel_id)
        if channel_id == "channel.direct":
            return ChannelResult(channel_id, True, candidate, 0.6)
        if channel_id == "channel.independent-critique":
            assert task["candidate"] == candidate
            assert task["candidate_confidence"] == 0.6
            return ChannelResult(channel_id, True, {"objections": []}, 1.0)
        if channel_id == "channel.verifier-guided":
            assert task["candidate"] == candidate
            return ChannelResult(channel_id, False, {"candidate_verified": False}, 0.0)
        return ChannelResult(channel_id, True, {"disposition": "SUPPORTED"}, 1.0)

    with patch("app.hyper_inference.router.run_channel", side_effect=channel):
        result = AdaptiveInferenceRouter().route(
            objective="compare options", agent_id="a01", complexity="medium", agent_permissions=set()
        )
    assert calls.index("channel.direct") < calls.index("channel.independent-critique")
    assert calls.index("channel.independent-critique") < calls.index("channel.verifier-guided")
    assert result.conclusion["best_result"] == candidate
    assert result.conclusion["confidence"] == 0.6
    assert result.conclusion["confidence_kind"] == "heuristic_uncalibrated"
    assert result.conclusion["verified"] is False


def test_raw_confidence_does_not_override_declared_candidate_order():
    rows = [
        ChannelResult("channel.direct", True, {"proposition": "first"}, 0.4),
        ChannelResult("channel.parallel-hypotheses", True, {"proposition": "second"}, 0.99),
        ChannelResult("channel.independent-critique", True, {"objections": []}, 1.0),
    ]
    assert AdaptiveInferenceRouter._best_result(rows) == {"proposition": "first"}
    assert AdaptiveInferenceRouter._best_confidence(rows) == 0.4


def test_planning_and_review_only_results_cannot_become_answers():
    rows = [
        ChannelResult("channel.direct", True, {"planning_only": True}, 1.0),
        ChannelResult("channel.multi-agent-debate", True, {"disposition": "SUPPORTED"}, 1.0),
        ChannelResult("channel.retrieval-grounded", True, {"grounded_evidence": []}, 1.0),
        ChannelResult("channel.verifier-guided", True, {"candidate_verified": True}, 1.0),
    ]
    assert AdaptiveInferenceRouter._best_result(rows) == {}
    assert AdaptiveInferenceRouter._best_confidence(rows) == 0.0


def test_structured_hypothesis_is_reviewed_as_a_proposition():
    result = run_channel(
        "channel.independent-critique",
        {"candidate": {"best_explanation": {"proposition": "test hypothesis"}}, "candidate_confidence": 0.6},
    )
    assert result.result["rule_based_only"] is True
    assert result.contradictions == ()


def test_critique_does_not_ignore_candidate_score():
    result = run_channel(
        "channel.independent-critique",
        {"candidate": {"proposition": "test hypothesis"}, "candidate_confidence": 1.0},
    )
    assert "candidate confidence is implausibly certain" in result.contradictions


def test_critique_checks_observation_coverage_without_debate():
    for explains, expected in (
        ([0], "candidate leaves observations unexplained"),
        ([0, 2], "candidate has invalid observation references"),
        ([True, 0], "candidate has invalid observation references"),
        ([0, 1], None),
    ):
        result = run_channel(
            "channel.independent-critique",
            {
                "candidate": {"best_explanation": {"proposition": "test", "explains": explains}},
                "observations": ["first", "second"],
                "candidate_confidence": 0.6,
            },
        )
        assert result.contradictions == ((expected,) if expected else ())
        assert result.confidence == 0.0
        assert result.result["independent_review_verified"] is False
