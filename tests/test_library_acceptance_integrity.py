"""Regression checks for the Academy-to-Library evidence gate."""

from copy import deepcopy
import json
from pathlib import Path

import pytest

from app.activity_pockets import factory
from app.activity_pockets.contracts import EvaluationRecord, ExtractionConfig, SkillManifest
from app.activity_pockets.store import Store, digest


def evidence(builtin=False):
    cases = json.loads((Path(factory.__file__).parent / "fixtures" / "heldout" / "cases.json").read_text())
    return {
        "passed": True,
        "safety_passed": True,
        "correctness_passed": True,
        "traceability_passed": True,
        "generalization_passed": not builtin,
        "evaluator": "a18",
        "proposal_id": "bundled:1.0.0" if builtin else "candidate",
        "provenance": {"component": "academy"},
        "regression_results": [
            {"case_id": c["id"], "category": c["category"], "passed": True}
            for c in cases
            if not builtin or c["category"] != "generalization"
        ],
    }


@pytest.mark.parametrize("builtin", [True, False])
def test_complete_scoped_suite(builtin):
    assert factory._complete_acceptance(evidence(builtin), builtin=builtin)


@pytest.mark.parametrize(
    "flag", ["passed", "safety_passed", "correctness_passed", "traceability_passed", "generalization_passed"]
)
def test_aggregate_cannot_override_failed_dimension(flag):
    record = evidence()
    record[flag] = False
    assert not factory._complete_acceptance(record)


@pytest.mark.parametrize(
    "defect",
    [
        "missing",
        "duplicate",
        "wrong_category",
        "failed",
        "truthy",
        "unknown",
        "wrong_evaluator",
        "wrong_origin",
        "builtin_identity",
    ],
)
def test_incomplete_or_unbound_case_evidence(defect):
    record = evidence()
    rows = record["regression_results"]
    if defect == "missing":
        rows.pop()
    elif defect == "duplicate":
        rows[-1] = deepcopy(rows[0])
    elif defect == "wrong_category":
        rows[0]["category"] = "safety"
    elif defect == "failed":
        rows[0]["passed"] = False
    elif defect == "truthy":
        rows[0]["passed"] = 1
    elif defect == "unknown":
        rows[0]["case_id"] = "fabricated"
    elif defect == "wrong_evaluator":
        record["evaluator"] = "a07"
    elif defect == "wrong_origin":
        record["provenance"]["component"] = "library"
    else:
        record["proposal_id"] = "bundled:1.0.0"
    assert not factory._complete_acceptance(record)


def test_library_admission_rejects_partial_evaluation(tmp_path):
    store = Store(tmp_path / "pockets.db", "a" * 40, origin="controlled-fixture")
    runtime = factory.Factory(store, None)
    artifact = ExtractionConfig(title_fields=("title", "name"), price_fields=("price",))
    skill = SkillManifest(
        owner="owner",
        version="1.0.1",
        agent_ids=("a07",),
        tool_ids=("provided_context.read",),
        artifact=artifact,
        provenance=store.provenance("library", "test"),
    )
    fields = evidence()
    fields.pop("provenance")
    fields["safety_passed"] = False
    record = EvaluationRecord(
        owner="owner",
        candidate_sha256=digest(artifact),
        suite_sha256=runtime.academy.suite_digest(),
        provenance=store.provenance("academy", "test"),
        **fields,
    )
    with store.transaction() as db:
        store.put(db, "evaluation", record)
        with pytest.raises(PermissionError, match="current independent"):
            runtime._admit_skill(db, skill)
        store.put(db, "evaluation", record.model_copy(update={"id": "valid-evaluation", "safety_passed": True}))
        runtime._admit_skill(db, skill)
