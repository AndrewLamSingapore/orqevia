import json

import pytest

from scripts.civilian_institutional_learning import learning_report
from scripts.civilian_metacognitive_audit import arithmetic, audit_learning, crosscheck_learning
from scripts.civilian_predictive_benchmark import fingerprint, run_benchmark


def raw():
    return json.dumps(run_benchmark()).encode("utf-8")


def test_separate_arithmetic_known_values():
    assert arithmetic((0, 0, 0, 0, 0, 10, 20, 30, 20, 30)) == [(10, 0), (10, 0), (10, 20), (10, 20)]


def test_crosscheck_original_learning():
    policy, totals = crosscheck_learning(learning_report(raw()))
    assert policy["oscillation"]["selected"] == "persistence"
    assert totals == {"count": 16, "prior_error": 270, "learned_error": 150, "persistence_error": 240}


def test_shift_preserves_contradiction_and_quarantines():
    result = audit_learning(raw())
    assert result["belief_state"] == "CONTRADICTED"
    assert result["supporting_evidence"] == ["prior-evaluation"]
    assert result["counterevidence"] == ["shift-evaluation"]
    assert result["regressed_families"] == ["linear", "reversal"]
    assert result["shifted_totals"] == {"count": 16, "prior_error": 480, "learned_error": 600, "persistence_error": 360}
    assert result["disposition"] == "quarantine_candidate"
    assert result["fallback"] == "persistence_advisory_only"
    assert result["action_authorized"] is False
    assert result["publication_authorized"] is False
    assert result["rollback_executed"] is False


def test_calibration_and_receipt_deterministic():
    result = audit_learning(raw())
    assert result == audit_learning(raw())
    assert result["calibration"]["count"] == 16
    assert 0 <= result["calibration"]["brier"] <= 1
    assert 0 <= result["calibration"]["ece_5_bins"] <= 1
    sha = result.pop("receipt_sha256")
    assert sha == fingerprint(result)


@pytest.mark.parametrize("defect", ["policy", "wins", "total", "family", "missing", "boolean"])
def test_independent_numeric_mismatch(defect):
    report = learning_report(raw())
    if defect == "policy":
        report["lessons"]["linear"]["selected"] = "persistence"
    elif defect == "wins":
        report["lessons"]["linear"]["trend_wins"] = 0
    elif defect == "total":
        report["totals"]["learned_error"] = 0
    elif defect == "family":
        report["evaluation"]["linear"]["learned_error"] = 1
    elif defect == "missing":
        del report["evaluation"]["linear"]
    else:
        report["evaluation"]["constant"]["learned_error"] = False
    report.pop("receipt_sha256")
    report["receipt_sha256"] = fingerprint(report)
    with pytest.raises(ValueError, match="mismatch"):
        crosscheck_learning(report)


def test_tampered_benchmark_rejected():
    data = run_benchmark()
    data["action_authorized"] = True
    with pytest.raises(ValueError, match="mismatch"):
        audit_learning(json.dumps(data).encode("utf-8"))
