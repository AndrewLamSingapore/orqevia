import pytest

from app.predictive_intelligence import evaluate_last_value_baseline


@pytest.mark.parametrize("window", [0, -1, True, 1.5])
@pytest.mark.parametrize("parameter", ["min_train", "horizon"])
def test_invalid_window_rejected(window, parameter):
    with pytest.raises(ValueError, match="positive integer"):
        evaluate_last_value_baseline([], **{parameter: window})


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_observation_rejected(value):
    with pytest.raises(ValueError, match="finite"):
        evaluate_last_value_baseline([("2026-01-01", value)])


def test_error_overflow_rejected():
    with pytest.raises(ValueError, match="finite"):
        evaluate_last_value_baseline([("2026-01-01", -1e308), ("2026-01-02", 1e308)], min_train=1)


def test_minimum_training_window_uses_only_prior_observation():
    result = evaluate_last_value_baseline([("2026-01-01", 2), ("2026-01-02", 9)], min_train=1)
    assert result.predictions == [("2026-01-02", 2)]
    assert result.mae == 7
