import json

import pytest

from app.governed_knowledge import AccessContext, GovernedKnowledgeStore
from scripts.civilian_predictive_benchmark import fingerprint, run_benchmark
from scripts.civilian_institutional_learning import (
    learning_report,
    retain_candidate,
    retrieve_candidate,
    evaluate_retained_candidate,
)


def report():
    return learning_report(json.dumps(run_benchmark()).encode("utf-8"))


def test_deterministic_receipt_and_no_authority():
    result = report()
    assert result == report()
    assert result["academy_training"] == "s-data-01"
    assert result["academy_assessment"] == "s-data-02"
    assert result["academy_status"] == "assessed_not_certified"
    assert result["action_authorized"] is False
    assert result["publication_authorized"] is False
    sha = result.pop("receipt_sha256")
    assert sha == fingerprint(result)


def test_retains_all_families_and_detects_weakness():
    result = report()
    assert set(result["lessons"]) == set(result["evaluation"]) == {"constant", "linear", "reversal", "oscillation"}
    oscillation = result["lessons"]["oscillation"]
    assert oscillation["trend_losses"] == 4
    assert oscillation["recurring_weakness"] is True
    assert oscillation["selected"] == "persistence"
    assert result["lessons"]["linear"]["selected"] == "trend"
    for family in result["lessons"].values():
        assert family["trend_wins"] + family["trend_losses"] + family["ties"] == 4


def test_frozen_policy_evaluation_and_improvement():
    result = report()
    assert result["policy_sha256"] == fingerprint(result["lessons"])
    assert result["totals"] == {"count": 16, "prior_error": 270, "learned_error": 150, "persistence_error": 240}
    assert result["improved_over_trend"] is True
    assert result["improved_over_persistence"] is True
    for name, family in result["evaluation"].items():
        assert family["dataset_sha256"] != result["lessons"][name]["training_family_sha256"]
        assert family["selected"] == result["lessons"][name]["selected"]
        assert family["count"] == len(family["cases"]) == 4


@pytest.mark.parametrize("defect", ["missing", "manipulated", "authority"])
def test_invalid_training_rejected(defect):
    data = run_benchmark()
    if defect == "missing":
        del data["families"]["oscillation"]
    elif defect == "manipulated":
        data["families"]["linear"]["trend_mae"] = 999
    else:
        data["action_authorized"] = True
    with pytest.raises(ValueError):
        learning_report(json.dumps(data).encode("utf-8"))


def test_persistence_reopen_and_owner_isolation(tmp_path):
    path = tmp_path / "learning.db"
    store = GovernedKnowledgeStore(path)
    owner = AccessContext("OWNER", "owner-a")
    other = AccessContext("OWNER", "owner-b")
    saved = retain_candidate(store, owner, report())
    assert retain_candidate(store, owner, report())["record_id"] == saved["record_id"]
    retrieved = retrieve_candidate(GovernedKnowledgeStore(path), owner, saved["record_id"])
    assert retrieved["value"] == report()
    assert retrieved["content_is_authority"] is False
    assert retrieved["memory_class"] == "INFERENCE"
    with pytest.raises(PermissionError):
        retrieve_candidate(store, other, saved["record_id"])


@pytest.mark.parametrize(
    "field,value",
    [
        ("action_authorized", True),
        ("publication_authorized", True),
        ("scope", "live"),
        ("receipt_sha256", "0" * 64),
        ("improved_over_trend", False),
        ("lessons", {}),
    ],
)
def test_rehashed_fabrication_rejected(tmp_path, field, value):
    store = GovernedKnowledgeStore(tmp_path / "learning.db")
    owner = AccessContext("OWNER", "owner-a")
    candidate = report()
    candidate[field] = value
    if field != "receipt_sha256":
        candidate.pop("receipt_sha256")
        candidate["receipt_sha256"] = fingerprint(candidate)
    with pytest.raises(ValueError, match="mismatch"):
        retain_candidate(store, owner, candidate)


def test_non_owner_cannot_retain(tmp_path):
    with pytest.raises(PermissionError):
        retain_candidate(
            GovernedKnowledgeStore(tmp_path / "learning.db"), AccessContext("MEMBER", "member-a"), report()
        )


def test_corrupted_store_rejected(tmp_path):
    store = GovernedKnowledgeStore(tmp_path / "learning.db")
    owner = AccessContext("OWNER", "owner-a")
    saved = retain_candidate(store, owner, report())
    with store.connect() as db:
        db.execute("update governed_memory set value_json='{}' where record_id=?", (saved["record_id"],))
    with pytest.raises(ValueError, match="integrity"):
        retrieve_candidate(store, owner, saved["record_id"])


def test_reloaded_policy_improves_on_third_fixture_set(tmp_path):
    path = tmp_path / "learning.db"
    owner = AccessContext("OWNER", "owner-a")
    saved = retain_candidate(GovernedKnowledgeStore(path), owner, report())
    followup = evaluate_retained_candidate(GovernedKnowledgeStore(path), owner, saved["record_id"])
    assert followup["parent_receipt_sha256"] == saved["value"]["receipt_sha256"]
    assert followup["policy_sha256"] == saved["value"]["policy_sha256"]
    assert followup["totals"] == {"count": 16, "prior_error": 360, "learned_error": 200, "persistence_error": 320}
    assert followup["improved_over_trend"] and followup["improved_over_persistence"]
    assert followup["action_authorized"] is False
    assert followup["publication_authorized"] is False
    for name, family in followup["families"].items():
        assert family["dataset_sha256"] not in (
            saved["value"]["lessons"][name]["training_family_sha256"],
            saved["value"]["evaluation"][name]["dataset_sha256"],
        )


@pytest.mark.parametrize("values,expected", [
    ([2500 + 10 * i for i in range(10)], "trend"),
    ([2500 + 20 * (i % 2) for i in range(10)], "persistence"),
    ([2500] * 10, "persistence"),
])
def test_causal_learning_requires_no_family_label(values, expected):
    from scripts.civilian_institutional_learning import causal_learning_report
    result = causal_learning_report(values)
    assert result == causal_learning_report(values)
    assert all(c["selected"] == expected for c in result["cases"])
    assert result["totals"]["adaptive_error"] == min(
        result["totals"]["trend_error"], result["totals"]["persistence_error"])
    assert result["action_authorized"] is False
    assert result["publication_authorized"] is False
    digest = result.pop("receipt_sha256")
    assert fingerprint(result) == digest


def test_causal_learning_target_and_future_mutations_do_not_change_current_choice():
    from scripts.civilian_institutional_learning import causal_learning_report
    values = [2500, 2510, 2520, 2530, 2540, 2550, 2540, 2530, 2520, 2510]
    base = causal_learning_report(values)
    for index, case in enumerate(base["cases"], start=6):
        altered = values[:index] + [9000] * (len(values) - index)
        comparison = causal_learning_report(altered)["cases"][index - 6]
        for key in ("selected", "prediction", "historical_losses", "input_prefix_sha256"):
            assert case[key] == comparison[key]
        assert case["actual"] != comparison["actual"]


def test_causal_learning_preserves_regime_change_failure():
    from scripts.civilian_institutional_learning import causal_learning_report
    result = causal_learning_report([2500, 2510, 2520, 2530, 2540, 2550, 2540, 2530, 2520, 2510])
    first = result["cases"][0]
    assert first["selected"] == "trend"
    assert abs(first["prediction"] - first["actual"]) > abs(first["persistence"] - first["actual"])
    assert result["totals"]["adaptive_error"] == sum(
        abs(c["prediction"] - c["actual"]) for c in result["cases"])


@pytest.mark.parametrize("values", [[2500] * 9, [True] * 10, [10001] * 10])
def test_causal_learning_rejects_invalid_fixtures(values):
    from scripts.civilian_institutional_learning import causal_learning_report
    with pytest.raises(ValueError):
        causal_learning_report(values)


def test_causal_learning_exhaustive_binary_increment_stress():
    """Retain losses on a fixed symmetric distribution, not only easy regimes."""
    from itertools import product

    from scripts.civilian_institutional_learning import causal_learning_report

    aggregate = {"adaptive_error": 0, "trend_error": 0, "persistence_error": 0}
    better = worse = mixed = 0
    evaluated = 0
    for increments in product((-10, 10), repeat=9):
        values = [2500]
        for increment in increments:
            values.append(values[-1] + increment)

        report = causal_learning_report(values)
        totals = report["totals"]
        assert totals["count"] == 4
        assert report["scope"] == "synthetic_only"
        assert report["action_authorized"] is False
        assert report["publication_authorized"] is False
        # Independent fixed-strategy oracle on the actual chronological targets.
        assert totals["persistence_error"] == sum(abs(i) for i in increments[5:])
        assert totals["trend_error"] == sum(
            abs(increments[i] - increments[i - 1]) for i in range(5, 9)
        )
        assert totals["adaptive_error"] == sum(
            abs(case["prediction"] - case["actual"]) for case in report["cases"]
        )
        adaptive = totals["adaptive_error"]
        fixed = (totals["trend_error"], totals["persistence_error"])
        assert report["improved_over_trend"] == (adaptive < fixed[0])
        assert report["improved_over_persistence"] == (adaptive < fixed[1])
        if adaptive < min(fixed):
            better += 1
        elif adaptive > max(fixed):
            worse += 1
        else:
            mixed += 1
        for key in aggregate:
            aggregate[key] += totals[key]
        evaluated += totals["count"]

    assert evaluated == 2048
    assert aggregate == {
        "adaptive_error": 20480,
        "trend_error": 20480,
        "persistence_error": 20480,
    }
    assert (better, worse, mixed) == (2, 86, 424)


def test_causal_learning_counterexample_loses_to_both_fixed_strategies():
    from scripts.civilian_institutional_learning import causal_learning_report

    values = [2500, 2490, 2480, 2470, 2460, 2470, 2460, 2450, 2440, 2430]
    result = causal_learning_report(values)
    assert result["totals"] == {
        "count": 4,
        "adaptive_error": 50,
        "trend_error": 20,
        "persistence_error": 40,
    }
    assert result["improved_over_trend"] is False
    assert result["improved_over_persistence"] is False
    assert result["action_authorized"] is False
    assert result["publication_authorized"] is False
