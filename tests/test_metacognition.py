import pytest

from app.metacognition import (Belief, ControlState, EpistemicState, Evidence, Hypothesis,
                               Strategy, assess, brier_score,
                               compete_hypotheses, decompose_uncertainty,
                               expected_calibration_error, revise,
                               select_strategy, should_stop)


def ev(i, supports=True, kind="deterministic_tool", **kw):
    return Evidence(i, "p", supports, kind, 1, **kw)


def test_unknown_without_evidence_and_no_authority():
    result = assess("p", [])
    assert result.state == EpistemicState.UNKNOWN
    assert result.confidence == 0
    assert not result.grants_authority and not result.may_trigger_consequential_tool


def test_model_assertion_is_only_inference():
    result = assess("p", [ev("m", kind="model_inference")])
    assert result.state == EpistemicState.INFERENCE
    assert result.confidence < .5


def test_verified_requires_authoritative_independent_high_quality_evidence():
    result = assess("p", [ev("x", authoritative=True, independently_verified=True)])
    assert result.state == EpistemicState.VERIFIED_FACT
    assert result.evidence_ids == ("x",)


def test_primary_record_alone_is_supported_not_verified():
    assert assess("p", [ev("r", kind="primary_record")]).state == EpistemicState.SUPPORTED_FACT


def test_contradiction_is_preserved_not_arbitrarily_resolved():
    result = assess("p", [ev("yes"), ev("no", False)])
    assert result.state == EpistemicState.CONTRADICTED
    assert result.evidence_ids == ("yes",) and result.counterevidence_ids == ("no",)
    assert "contradiction_requires_discriminating_evidence" in result.unknowns


def test_verbose_unsupported_assertion_has_zero_weight():
    result = assess("p", [ev("verbose", kind="unsupported_assertion")])
    assert result.state == EpistemicState.UNKNOWN and result.confidence == 0


def test_strategy_uses_expected_information_gain_per_cost():
    strategies = [Strategy("cheap", frozenset(), .5, .2), Strategy("big", frozenset(), .9, .8)]
    assert select_strategy(strategies, set(), 1).name == "cheap"


def test_strategy_respects_capability_budget_availability_and_failure():
    strategies = [Strategy("retrieval", frozenset({"net"}), .9, .2),
                  Strategy("compute", frozenset({"cpu"}), .7, .3),
                  Strategy("blocked", frozenset(), 1, .1, False)]
    assert select_strategy(strategies, {"cpu"}, .5, {"retrieval"}).name == "compute"
    assert select_strategy(strategies, set(), .05) is None


def test_reasoning_loop_stops_after_repeated_no_information():
    state = ControlState("x", observations=["same"] * 3)
    assert should_stop(state) == (True, "NO_NEW_INFORMATION")


def test_reasoning_budget_is_bounded():
    state = ControlState("x", iterations=8)
    assert should_stop(state) == (True, "BOUNDED_REASONING_LIMIT")


@pytest.mark.parametrize("disposition", ["VERIFIED", "ABSTAIN", "VERIFY_REQUIRED", "DEFERRED"])
def test_terminal_dispositions_stop(disposition):
    assert should_stop(ControlState("x", disposition=disposition))[0]


def test_revision_drops_stale_conclusion_without_current_evidence():
    previous = Belief("p", EpistemicState.VERIFIED_FACT, 1)
    revised = revise(previous, [])
    assert revised.state == EpistemicState.UNKNOWN
    assert "prior_conclusion_not_carried_without_current_evidence" in revised.unknowns


def test_revision_admits_prior_conclusion_wrong():
    previous = Belief("p", EpistemicState.SUPPORTED_FACT, .8)
    revised = revise(previous, [ev("counter", False)])
    assert revised.state == EpistemicState.CONTRADICTED
    assert revised.counterevidence_ids == ("counter",)


def test_brier_and_ece_are_measured():
    rows = [(1, True), (.8, True), (.2, False), (0, False)]
    assert brier_score(rows) == pytest.approx(.02)
    assert expected_calibration_error(rows, 5) == pytest.approx(.1)


@pytest.mark.parametrize("rows", [[], [(float("nan"), True)], [(1.1, True)]])
def test_calibration_rejects_invalid_input(rows):
    with pytest.raises(ValueError):
        brier_score(rows)


def test_conclusion_never_creates_authority_even_when_verified():
    result = assess("p", [ev("x", authoritative=True, independently_verified=True)])
    assert result.state == EpistemicState.VERIFIED_FACT
    assert result.grants_authority is False
    assert result.may_trigger_consequential_tool is False


def test_uncertainty_decomposition_is_explicit_and_sparse():
    assert decompose_uncertainty(conflicting_evidence=True, causal_ambiguity=True) == (
        "conflicting_evidence", "causal_ambiguity")


def test_hypotheses_compete_without_winner_becoming_fact():
    evidence = [
        Evidence("supports-a", "cause a", True, "deterministic_tool", 1),
        Evidence("against-a", "cause a", False, "deterministic_tool", 1),
        Evidence("supports-b", "cause b", True, "primary_record", 1),
    ]
    ranked = compete_hypotheses([
        Hypothesis("a", "cause a", .7, ("supports-a",), ("against-a",)),
        Hypothesis("b", "cause b", .4, ("supports-b",)),
        Hypothesis("c", "cause c", .3),
    ], evidence)
    assert {x.status for x in ranked} == {"CONTRADICTED", "SUPPORTED", "HYPOTHESIS"}
    assert all(x.status != "VERIFIED" for x in ranked)
    assert next(x for x in ranked if x.hypothesis_id == "a").discriminating_evidence_required


def test_hypothesis_prior_rejects_false_precision():
    with pytest.raises(ValueError):
        compete_hypotheses([Hypothesis("x", "x", float("nan"))], [])


def test_hypothesis_rejects_unrelated_proposition():
    with pytest.raises(ValueError, match="proposition and polarity"):
        compete_hypotheses([Hypothesis("h", "other", .5, ("e",))], [ev("e")])


def test_hypothesis_rejects_counterevidence_as_support():
    with pytest.raises(ValueError, match="proposition and polarity"):
        compete_hypotheses([Hypothesis("h", "p", .5, ("e",))], [ev("e", False)])


def test_hypothesis_rejects_support_as_counterevidence():
    with pytest.raises(ValueError, match="proposition and polarity"):
        compete_hypotheses([Hypothesis("h", "p", .5, (), ("e",))], [ev("e")])


def test_counterevidence_only_is_contradicted():
    row = compete_hypotheses([Hypothesis("h", "p", .5, (), ("e",))], [ev("e", False)])[0]
    assert row.status == "CONTRADICTED"
    assert row.discriminating_evidence_required


def test_missing_reference_requires_discriminating_evidence():
    row = compete_hypotheses([Hypothesis("h", "p", .5, ("e", "missing"))], [ev("e")])[0]
    assert row.discriminating_evidence_required


def test_duplicate_hypothesis_identity_rejected():
    with pytest.raises(ValueError, match="identity"):
        compete_hypotheses([Hypothesis("h", "p", .5), Hypothesis("h", "q", .5)], [])


def test_boolean_hypothesis_prior_rejected():
    with pytest.raises(ValueError, match="prior"):
        compete_hypotheses([Hypothesis("h", "p", True)], [])


@pytest.mark.parametrize("flag", ["authoritative", "independently_verified"])
@pytest.mark.parametrize("value", ["false", 1, None])
def test_evidence_attestation_requires_literal_boolean(flag, value):
    flags = {"authoritative": True, "independently_verified": True}
    flags[flag] = value
    evidence = ev("malformed", **flags)
    with pytest.raises(ValueError, match="flags must be boolean"):
        assess("p", [evidence])
    with pytest.raises(ValueError, match="flags must be boolean"):
        compete_hypotheses([Hypothesis("h", "p", .5, ("malformed",))], [evidence])


@pytest.mark.parametrize("available", ["false", "true", 0, 1, None, [], {}])
def test_strategy_availability_cannot_be_truthy_or_falsy_metadata(available):
    with pytest.raises(ValueError, match="availability must be boolean"):
        select_strategy([Strategy("bad", frozenset(), 1, 1, available)], set(), 1)


@pytest.mark.parametrize("strategy", [
    Strategy("bad", "cpu", 1, 1),
    Strategy("bad", frozenset(), True, 1),
    Strategy("bad", frozenset(), .5, True),
    Strategy("bad", frozenset(), float("nan"), 1),
    Strategy("bad", frozenset(), .5, 10**500),
    Strategy("bad", frozenset(), 1, 5e-324),
    Strategy("", frozenset(), 1, 1),
])
def test_metacognitive_selection_rejects_malformed_strategy(strategy):
    with pytest.raises(ValueError):
        select_strategy([strategy], set(), 1)


def test_conflicting_availability_for_same_identity_is_rejected():
    with pytest.raises(ValueError, match="unique"):
        select_strategy([Strategy("same", frozenset(), 1, 1, False),
                         Strategy("same", frozenset(), .5, 1, True)], set(), 1)


@pytest.mark.parametrize("budget", [True, "1", None, -1, float("inf"), 10**500])
def test_metacognitive_budget_rejects_invalid_types(budget):
    with pytest.raises(ValueError, match="budget"):
        select_strategy([Strategy("ok", frozenset(), 1, 1)], set(), budget)


def test_domain_experiment_uses_bounded_information_gain():
    import hashlib
    import json
    from scripts.qualify_python_domains import qualify_experimental_reasoning

    observations = {
        "baseline": "all_clear", "missing": "more_information_needed",
        "stale": "more_information_needed", "nitrite": "needs_attention",
        "nitrate": "needs_attention",
    }
    raw = json.dumps({"result": {"observations": [
        {"scenario": key, "state": state} for key, state in observations.items()
    ]}}).encode()
    contributions = [({"fields": ["fixture", "velyqua"]}, raw)]
    manifest = {"contributions": {"velyqua": {
        "artifact_sha256": hashlib.sha256(raw).hexdigest()
    }}}
    # Isolated selector-contract regression, not a signed-domain admission test.
    result = qualify_experimental_reasoning(
        manifest, contributions,
        lambda values: manifest if values == contributions else None,
    )
    assert result["simulated_rule_recoveries"] == 4
    assert result["withheld_observations_correct"] == 2
    assert result["supported_rule"] == "rule-11"
    assert result["execution_authorized"] is False
