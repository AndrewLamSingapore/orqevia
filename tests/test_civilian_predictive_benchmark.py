import pytest

from scripts.civilian_predictive_benchmark import FIXTURES, compare_series, run_benchmark


def test_reproducible_evidence_and_all_families():
    first = run_benchmark()
    assert first == run_benchmark()
    assert len(first["dataset_sha256"]) == 64
    assert set(first["families"]) == {name for name, _ in FIXTURES}
    assert first["action_authorized"] is False
    assert sum(f["holdout_count"] for f in first["families"].values()) == 16


@pytest.mark.parametrize(
    "name,base,trend,covered",
    [
        ("constant", 0, 0, 4),
        ("linear", 10, 0, 4),
        ("reversal", 10, 5, 3),
        ("oscillation", 20, 40, 4),
    ],
)
def test_predeclared_case_outcomes(name, base, trend, covered):
    result = run_benchmark()["families"][name]
    assert result["baseline_mae"] == base
    assert result["trend_mae"] == trend
    assert result["interval_coverage_count"] == covered
    assert result["decision"] == "withhold_operational_recommendation"
    assert result["action_authorized"] is False
    assert result["interval_kind"] == "training_max_residual_not_calibrated"


def test_future_target_change_cannot_change_prior_forecast_or_interval():
    values = list(dict(FIXTURES)["linear"])
    a = compare_series(values)
    values[6] += 50
    b = compare_series(values)
    for key in ("trend", "persistence", "interval", "input_prefix_sha256"):
        assert a["cases"][0][key] == b["cases"][0][key]
    assert a["dataset_sha256"] != b["dataset_sha256"]
    assert a["cases"][1]["input_prefix_sha256"] != b["cases"][1]["input_prefix_sha256"]
    assert a["interval_radius"] == b["interval_radius"]


@pytest.mark.parametrize(
    "values",
    [
        [2500] * 9,
        [2500] * 129,
        [True] * 10,
        [2500.0] * 10,
        [10001] * 10,
        ["2500"] * 10,
    ],
)
def test_invalid_fixture_rejected(values):
    with pytest.raises(ValueError):
        compare_series(values)
