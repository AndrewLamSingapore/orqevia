import json

import pytest

from app.governed_knowledge import AccessContext, GovernedKnowledgeStore
from scripts.civilian_predictive_benchmark import fingerprint, run_benchmark
from scripts.civilian_institutional_learning import (
    learning_report, retain_candidate, retrieve_candidate, evaluate_retained_candidate,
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
    assert set(result["lessons"]) == set(result["evaluation"]) == {
        "constant", "linear", "reversal", "oscillation"}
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
    assert result["totals"] == {"count": 16, "prior_error": 270,
                                "learned_error": 150, "persistence_error": 240}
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


@pytest.mark.parametrize("field,value", [
    ("action_authorized", True), ("publication_authorized", True),
    ("scope", "live"), ("receipt_sha256", "0"*64),
    ("improved_over_trend", False), ("lessons", {}),
])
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
        retain_candidate(GovernedKnowledgeStore(tmp_path / "learning.db"),
                         AccessContext("MEMBER", "member-a"), report())


def test_corrupted_store_rejected(tmp_path):
    store = GovernedKnowledgeStore(tmp_path / "learning.db")
    owner = AccessContext("OWNER", "owner-a")
    saved = retain_candidate(store, owner, report())
    with store.connect() as db:
        db.execute("update governed_memory set value_json='{}' where record_id=?",
                   (saved["record_id"],))
    with pytest.raises(ValueError, match="integrity"):
        retrieve_candidate(store, owner, saved["record_id"])


def test_reloaded_policy_improves_on_third_fixture_set(tmp_path):
    path = tmp_path / "learning.db"
    owner = AccessContext("OWNER", "owner-a")
    saved = retain_candidate(GovernedKnowledgeStore(path), owner, report())
    followup = evaluate_retained_candidate(GovernedKnowledgeStore(path), owner, saved["record_id"])
    assert followup["parent_receipt_sha256"] == saved["value"]["receipt_sha256"]
    assert followup["policy_sha256"] == saved["value"]["policy_sha256"]
    assert followup["totals"] == {"count": 16, "prior_error": 360,
                                  "learned_error": 200, "persistence_error": 320}
    assert followup["improved_over_trend"] and followup["improved_over_persistence"]
    assert followup["action_authorized"] is False
    assert followup["publication_authorized"] is False
    for name, family in followup["families"].items():
        assert family["dataset_sha256"] not in (
            saved["value"]["lessons"][name]["training_family_sha256"],
            saved["value"]["evaluation"][name]["dataset_sha256"])
