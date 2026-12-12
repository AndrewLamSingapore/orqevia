"""Offline qualification must preserve uncertainty and exact evidence identity."""

import hashlib

import pytest

from app.hyper_inference.retrieval_qualification import evaluate_retrieval

REVISION = "a" * 40


def passage(text="expected passage", version=1):
    return {
        "document_id": "b" * 64,
        "document_version": version,
        "page": None,
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "passage": text,
        "similarity": 0.9,
        "content_is_authority": False,
        "instructions_may_execute": False,
    }


def label(item):
    return {key: item[key] for key in ("document_id", "document_version", "page", "sha256")}


def evaluate(cases, observations, **kwargs):
    return evaluate_retrieval(cases, observations, dataset_id="fixture", source_revision=REVISION, **kwargs)


def case(case_id, relevant, language="en"):
    return {"case_id": case_id, "language": language, "relevant": relevant}


def observation(case_id, results, status=None, **kwargs):
    return {
        "case_id": case_id,
        "response": {"status": status or ("RETRIEVED" if results else "NO_EVIDENCE"), "results": results},
        **kwargs,
    }


def test_ranked_retrieval_metrics_by_language_and_no_implicit_calibration():
    expected = passage()
    report = evaluate(
        [case("en", [label(expected)]), case("zh", [], "zh")],
        [observation("en", [passage("distractor"), expected]), observation("zh", [])],
    )
    assert report["overall"]["mrr_at_k"] == 0.5
    assert report["overall"]["hit_at_k"] == 1
    assert report["by_language"]["zh"]["no_evidence_correct_abstention_rate"] == 1
    assert report["overall"]["calibration"]["brier"] is None
    assert report["label_independence_verified"] is False
    assert report["promotion_authorized"] is False
    assert "passage" not in report["rows"][0]


def test_wrong_document_version_does_not_match():
    report = evaluate([case("a", [label(passage())])], [observation("a", [passage(version=2)])])
    assert report["overall"]["hit_at_k"] == 0


def test_failure_not_credited_as_correct_abstention():
    report = evaluate([case("a", [])], [observation("a", [], status="FAILED", probability=0.9)])
    assert report["overall"]["no_evidence_correct_abstention_rate"] == 0
    assert report["overall"]["failed_observations"] == 1
    assert report["overall"]["calibration"]["brier"] == 0.81


def test_irrelevant_passage_on_unanswerable_query_is_false_positive():
    report = evaluate([case("a", [])], [observation("a", [passage()])])
    assert report["overall"]["no_evidence_false_positive_rate"] == 1


@pytest.mark.parametrize(
    "mutation",
    [
        {"passage": "tampered"},
        {"content_is_authority": True},
        {"instructions_may_execute": True},
        {"similarity": float("nan")},
        {"document_version": True},
    ],
)
def test_invalid_passage_rejected(mutation):
    item = {**passage(), **mutation}
    with pytest.raises(ValueError):
        evaluate([case("a", [])], [observation("a", [item])])


def test_duplicate_results_or_missing_observations_rejected():
    item = passage()
    with pytest.raises(ValueError):
        evaluate([case("a", [])], [observation("a", [item, item])])
    with pytest.raises(ValueError):
        evaluate([case("a", [])], [])


def test_invalid_probability_rejected():
    with pytest.raises(ValueError):
        evaluate([case("a", [])], [observation("a", [], probability=True)])
