"""Offline contract tests; no model is invoked."""

import json
from pathlib import Path

import pytest

from scripts.qualify_semantic_holdout import (
    FILES,
    MAX_BYTES,
    MODEL,
    REVISION,
    SCHEMA,
    inputs,
    observe,
    read_manifest,
    score,
    sha,
)


def encode(value):
    return json.dumps(value).encode()


def observation(row, relation="neutral", assessment="NEUTRAL", scores=None):
    return {
        "protocol": "orqevia.semantic.v1",
        "model": MODEL,
        "revision": REVISION,
        "model_sha256": FILES["model.onnx"],
        "premise_sha256": sha(row["premise"].encode()),
        "claim_sha256": sha(row["claim"].encode()),
        "formal_proof": False,
        "source_authenticity_verified": False,
        "may_persist_as_verified_fact": False,
        "grants_execution_authority": False,
        "uncalibrated_model_scores": scores or {"neutral": 0.9, "contradiction": 0.05, "entailment": 0.05},
        "elapsed_seconds": 0.02,
        "relation": relation,
        "assessment": assessment,
    }


def fixture():
    rows = [{"id": "a", "premise": "A record exists.", "claim": "Another record exists."}]
    labels = {"a": "neutral"}
    bundle = {"schema": SCHEMA, "input_sha256": sha(encode(rows)), "observations": []}
    bundle["observations"].append({"id": "a", "observation": observation(rows[0])})
    return rows, labels, bundle


def evaluate(rows, labels, bundle):
    raw, label_raw, obs = map(encode, (rows, labels, bundle))
    return score(raw, sha(raw), label_raw, sha(label_raw), obs, sha(obs))


def test_complete_split_manifest():
    result = evaluate(*fixture())
    assert result["top_correct"] == result["decided_correct"] == result["decided"] == 1
    assert result["external_custody_verified"] is False
    assert result["runtime_authenticity_verified"] is False
    assert result["library_publication_authorized"] is False
    assert result["production_qualified"] is False
    assert result["action_authorized"] is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("revision", "wrong"),
        ("claim_sha256", "0" * 64),
        ("grants_execution_authority", 0),
        ("formal_proof", True),
        ("relation", "entailment"),
        ("assessment", "ENTAILMENT"),
        ("elapsed_seconds", -1),
        ("uncalibrated_model_scores", {"neutral": 1, "contradiction": 1, "entailment": 0}),
    ],
)
def test_rehashed_tampering_rejected(field, value):
    rows, labels, bundle = fixture()
    bundle["observations"][0]["observation"][field] = value
    with pytest.raises(ValueError):
        evaluate(rows, labels, bundle)


def test_false_contradiction_preserved():
    rows, labels, bundle = fixture()
    bundle["observations"][0]["observation"] = observation(
        rows[0], "contradiction", "CONTRADICTION", {"neutral": 0.01, "contradiction": 0.98, "entailment": 0.01}
    )
    result = evaluate(rows, labels, bundle)
    assert result["false_confident_contradictions"] == ["a"]
    assert result["top_correct"] == 0
    assert result["confusion"]["neutral"]["contradiction"] == 1


def test_tied_scores_abstain():
    rows, labels, bundle = fixture()
    bundle["observations"][0]["observation"] = observation(
        rows[0], "neutral", "UNCERTAIN", {"neutral": 0.4, "contradiction": 0.4, "entailment": 0.2}
    )
    result = evaluate(rows, labels, bundle)
    assert result["decided"] == 0
    assert result["decided_correct"] == 0


@pytest.mark.parametrize("defect", ["missing_label", "extra_label", "missing_observation", "wrong_id", "missing_field"])
def test_incomplete_evidence_rejected(defect):
    rows, labels, bundle = fixture()
    if defect == "missing_label":
        labels.clear()
    elif defect == "extra_label":
        labels["b"] = "neutral"
    elif defect == "missing_observation":
        bundle["observations"].clear()
    elif defect == "wrong_id":
        bundle["observations"][0]["id"] = "b"
    else:
        del bundle["observations"][0]["observation"]["revision"]
    with pytest.raises(ValueError):
        evaluate(rows, labels, bundle)


@pytest.mark.parametrize(
    "raw",
    [
        b"[]",
        b'[{"id":"a","id":"b","premise":"P","claim":"C"}]',
        b'[{"id":"a","premise":"P","claim":"C","expected":"neutral"}]',
        b'[{"id":"a","premise":"P","claim":"C"},{"id":"b","premise":"P","claim":"C"}]',
        b'[{"id":"a","premise":NaN,"claim":"C"}]',
    ],
)
def test_manifest_constraints(raw):
    with pytest.raises(ValueError):
        inputs(raw, sha(raw))


def test_digest_mismatch_and_isolated_host_gate(monkeypatch):
    rows, _, _ = fixture()
    raw = encode(rows)
    with pytest.raises(ValueError, match="digest"):
        inputs(raw, "0" * 64)
    monkeypatch.delenv("ORQEVIA_BENCHMARK_ISOLATED_HOST", raising=False)
    with pytest.raises(PermissionError):
        observe(raw, sha(raw))


def test_archived_model_receipt_recomputation():
    path = Path(__file__).resolve().parents[1] / "docs/evidence/orqevia2-20261023/nli-standard-qualification.json"
    archived = json.loads(path.read_text(encoding="utf-8"))["observation"]["cases"]
    rows = [{"id": str(c["case"]), "premise": c["premise"], "claim": c["claim"]} for c in archived]
    labels = {str(c["case"]): c["expected"] for c in archived}
    bundle = {
        "schema": SCHEMA,
        "input_sha256": sha(encode(rows)),
        "observations": [{"id": str(c["case"]), "observation": c} for c in archived],
    }
    result = evaluate(rows, labels, bundle)
    assert result["count"] == 16
    assert result["top_correct"] == 14
    assert result["decided"] == 15
    assert result["decided_correct"] == 13
    assert result["false_confident_entailments"] == []
    assert result["false_confident_contradictions"] == ["12", "13"]


@pytest.mark.parametrize("size", [0, MAX_BYTES + 1])
def test_manifest_file_size_rejected(tmp_path, size):
    path = tmp_path / "manifest.json"
    path.write_bytes(b"x" * size)
    with pytest.raises(ValueError, match="size"):
        read_manifest(path)


def test_manifest_read_boundary(tmp_path):
    path = tmp_path / "manifest.json"
    raw = b"x" * MAX_BYTES
    path.write_bytes(raw)
    assert read_manifest(path) == raw


def test_per_class_coverage_is_not_inferred_for_absent_classes():
    result = evaluate(*fixture())
    assert result["by_class"]["neutral"] == {"count": 1, "top_correct": 1, "decided": 1, "decided_correct": 1}
    assert result["by_class"]["entailment"] == {"count": 0, "top_correct": 0, "decided": 0, "decided_correct": 0}
    assert result["by_class"]["contradiction"] == result["by_class"]["entailment"]
