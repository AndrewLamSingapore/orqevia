import json

import pytest

from scripts.civilian_predictive_benchmark import fingerprint, run_benchmark
from scripts.civilian_predictive_decision import assess_benchmark


def encode(report):
    return json.dumps(report).encode("utf-8")


def test_complete_evidence_bound_decision():
    benchmark = run_benchmark()
    result = assess_benchmark(encode(benchmark))
    assert result["benchmark_sha256"] == fingerprint(benchmark)
    assert result["dataset_sha256"] == benchmark["dataset_sha256"]
    assert result["holdout_count"] == 16
    assert result["interval_coverage_count"] == 15
    assert result["action_authorized"] is False
    assert result["decision"] == "withhold_operational_recommendation"
    assert result["verification"] == "same_source_recomputed_synthetic_only"
    assert {k: v["trend_relative_to_baseline"] for k, v in result["family_results"].items()} == {
        "constant": "equal",
        "linear": "better",
        "reversal": "better",
        "oscillation": "worse",
    }
    digest = result.pop("decision_sha256")
    assert digest == fingerprint(result)


def test_reproducible_despite_json_key_order():
    benchmark = run_benchmark()
    assert assess_benchmark(encode(benchmark)) == assess_benchmark(
        json.dumps(benchmark, sort_keys=True).encode("utf-8")
    )


@pytest.mark.parametrize(
    "field,value",
    [
        ("dataset_sha256", "0" * 64),
        ("action_authorized", True),
        ("action_authorized", 0),
        ("scope", "measured"),
        ("schema", "unknown"),
        ("decision", "execute"),
    ],
)
def test_top_level_tampering_rejected(field, value):
    benchmark = run_benchmark()
    benchmark[field] = value
    with pytest.raises(ValueError, match="mismatch"):
        assess_benchmark(encode(benchmark))


def test_missing_family_rejected():
    benchmark = run_benchmark()
    del benchmark["families"]["oscillation"]
    with pytest.raises(ValueError, match="mismatch"):
        assess_benchmark(encode(benchmark))


@pytest.mark.parametrize(
    "field,value",
    [
        ("trend_mae", 0),
        ("holdout_count", 3),
        ("interval_coverage_count", 3),
        ("action_authorized", True),
    ],
)
def test_nested_summary_tampering_rejected(field, value):
    benchmark = run_benchmark()
    benchmark["families"]["oscillation"][field] = value
    with pytest.raises(ValueError, match="mismatch"):
        assess_benchmark(encode(benchmark))


def test_modified_case_rejected_even_with_unchanged_summary():
    benchmark = run_benchmark()
    benchmark["families"]["linear"]["cases"][0]["actual"] += 1
    with pytest.raises(ValueError, match="mismatch"):
        assess_benchmark(encode(benchmark))


@pytest.mark.parametrize(
    "raw",
    [
        b'{"schema":1,"schema":2}',
        b'{"value":NaN}',
        b"\xff",
        b"x" * 32769,
        b"",
        b"[]",
    ],
)
def test_malformed_evidence_rejected(raw):
    with pytest.raises(ValueError):
        assess_benchmark(raw)
