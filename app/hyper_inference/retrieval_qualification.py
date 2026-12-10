"""Offline retrieval evaluation against externally supplied labelled cases.

This measures recorded rankings. It neither calls a model nor certifies
label independence, owner authorization, factual truth or production readiness.
Similarity scores are never interpreted as correctness probabilities.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from app.metacognition import brier_score, expected_calibration_error

_SHA = re.compile(r"[a-f0-9]{64}\Z")
_REVISION = re.compile(r"[a-f0-9]{40}\Z")


def _digest(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def _identity(row: Any) -> tuple:
    if not isinstance(row, dict):
        raise ValueError("passage identity must be an object")
    document, chunk = row.get("document_id"), row.get("sha256")
    version, page = row.get("document_version"), row.get("page")
    if (
        not isinstance(document, str)
        or not _SHA.fullmatch(document)
        or not isinstance(chunk, str)
        or not _SHA.fullmatch(chunk)
        or type(version) is not int
        or not 1 <= version <= 10**9
        or (page is not None and (type(page) is not int or not 1 <= page <= 100))
        or "page" not in row
    ):
        raise ValueError("invalid passage identity")
    return document, version, page, chunk


def _case_id(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_.-]{1,80}", value):
        raise ValueError("invalid case id")
    return value


def _summarize(rows: list[dict]) -> dict:
    positive = [row for row in rows if row["answerable"]]
    negative = [row for row in rows if not row["answerable"]]
    predictions = [(row["probability"], row["correct"]) for row in rows if row["probability"] is not None]
    return {
        "cases": len(rows),
        "answerable_cases": len(positive),
        "unanswerable_cases": len(negative),
        "failed_observations": sum(row["failed"] for row in rows),
        "hit_at_k": sum(row["hit"] for row in positive) / len(positive) if positive else None,
        "mean_recall_at_k": sum(row["recall"] for row in positive) / len(positive) if positive else None,
        "mrr_at_k": sum(row["rr"] for row in positive) / len(positive) if positive else None,
        "no_evidence_false_positive_rate": (
            sum(row["returned"] > 0 for row in negative) / len(negative) if negative else None
        ),
        "no_evidence_correct_abstention_rate": (
            sum(not row["failed"] and row["returned"] == 0 for row in negative) / len(negative)
            if negative
            else None
        ),
        "calibration": {
            "probability_coverage": len(predictions) / len(rows),
            "brier": brier_score(predictions) if predictions else None,
            "ece": expected_calibration_error(predictions) if predictions else None,
            "target": "retrieval_hit_or_correct_empty_result",
            "empirical_calibration_established": False,
        },
    }


def evaluate_retrieval(
    cases: list[dict], observations: list[dict], *, dataset_id: str, source_revision: str, top_k: int = 5
) -> dict:
    """Compare recorded local-knowledge results with exact labelled passage identities."""
    _case_id(dataset_id)
    if not isinstance(source_revision, str) or not _REVISION.fullmatch(source_revision):
        raise ValueError("source revision must be an exact Git SHA")
    if type(top_k) is not int or not 1 <= top_k <= 5:
        raise ValueError("invalid top_k")
    if not isinstance(cases, list) or not 1 <= len(cases) <= 1000:
        raise ValueError("invalid labelled case count")
    if not isinstance(observations, list) or len(observations) != len(cases):
        raise ValueError("one observation per case required")
    by_id = {}
    for observation in observations:
        if not isinstance(observation, dict) or set(observation) - {"case_id", "response", "probability"}:
            raise ValueError("invalid observation fields")
        case_id = _case_id(observation.get("case_id"))
        if case_id in by_id:
            raise ValueError("duplicate observation")
        by_id[case_id] = observation
    rows = []
    seen = set()
    for case in cases:
        if not isinstance(case, dict) or set(case) != {"case_id", "language", "relevant"}:
            raise ValueError("invalid labelled case fields")
        case_id = _case_id(case["case_id"])
        if case_id in seen or case_id not in by_id or case["language"] not in ("en", "zh"):
            raise ValueError("duplicate, missing or invalid case")
        seen.add(case_id)
        relevant = case["relevant"]
        if not isinstance(relevant, list) or len(relevant) > 100:
            raise ValueError("invalid relevance labels")
        expected = {_identity(item) for item in relevant}
        if len(expected) != len(relevant):
            raise ValueError("duplicate relevant identity")
        observation = by_id[case_id]
        response = observation.get("response")
        if not isinstance(response, dict) or response.get("status") not in ("RETRIEVED", "NO_EVIDENCE", "FAILED"):
            raise ValueError("invalid recorded response")
        retrieved = response.get("results")
        status = response["status"]
        if (
            not isinstance(retrieved, list)
            or len(retrieved) > top_k
            or (status == "RETRIEVED") != bool(retrieved)
        ):
            raise ValueError("response status and result count disagree")
        actual = []
        for item in retrieved:
            identity = _identity(item)
            passage = item.get("passage")
            similarity = item.get("similarity")
            if (
                not isinstance(passage, str)
                or not 1 <= len(passage) <= 1600
                or hashlib.sha256(passage.encode()).hexdigest() != identity[3]
                or item.get("content_is_authority") is not False
                or item.get("instructions_may_execute") is not False
                or type(similarity) not in (int, float)
                or not math.isfinite(similarity)
                or not -1.00001 <= similarity <= 1.00001
                or identity in actual
            ):
                raise ValueError("invalid or duplicate retrieved passage")
            actual.append(identity)
        probability = observation.get("probability")
        if probability is not None and (
            type(probability) not in (int, float) or not math.isfinite(probability) or not 0 <= probability <= 1
        ):
            raise ValueError("invalid separately recorded probability")
        hits = [index + 1 for index, identity in enumerate(actual) if identity in expected]
        failed = status == "FAILED"
        correct = not failed and (bool(hits) if expected else not actual)
        rows.append({
            "case_id": case_id,
            "language": case["language"],
            "answerable": bool(expected),
            "failed": failed,
            "hit": bool(hits),
            "recall": len(hits) / len(expected) if expected else 0.0,
            "rr": 1 / hits[0] if hits else 0.0,
            "returned": len(actual),
            "probability": probability,
            "correct": correct,
        })
    return {
        "schema": "orqevia.retrieval_qualification.v1",
        "dataset_id": dataset_id,
        "dataset_sha256": _digest(cases),
        "observations_sha256": _digest(observations),
        "source_revision": source_revision,
        "top_k": top_k,
        "scope": "externally_supplied_labels_and_recorded_results",
        "label_independence_verified": False,
        "production_quality_validated": False,
        "promotion_authorized": False,
        "overall": _summarize(rows),
        "by_language": {
            language: _summarize(group)
            for language in ("en", "zh")
            if (group := [row for row in rows if row["language"] == language])
        },
        "rows": rows,
    }
