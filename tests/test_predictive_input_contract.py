from datetime import datetime, timedelta, timezone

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


@pytest.mark.parametrize("timestamp_suffix", ["", "T00:00:00Z"])
@pytest.mark.parametrize("slope", [-3, -1, 0, 1, 3])
@pytest.mark.parametrize("horizon", [1, 2, 3])
def test_last_observation_evaluation_against_known_linear_series(slope, horizon, timestamp_suffix):
    rows = [(f"2026-12-{i+1:02}{timestamp_suffix}", 10 + slope * i) for i in range(20)]
    result = evaluate_last_value_baseline(reversed(rows), horizon=horizon, min_train=5)
    assert result.justified
    assert result.mae == pytest.approx(abs(slope) * horizon)
    assert result.predictions == [
        (rows[j + horizon - 1][0], rows[j - 1][1])
        for j in range(5, 21 - horizon)
    ]


@pytest.mark.parametrize("rows", [
    [("2026-12-01", 1), ("2026-12-01", 2)],
    [("2026-12-01", 1), ("2026-12-01", 1)],
    [("2026-12-01T00:00:00Z", 1), ("2026-12-01T08:00:00+08:00", 2)],
    [("2026-12-01T00:00:00Z", 1), ("2026-12-01T00:00:00.000000+00:00", 2)],
])
def test_duplicate_timestamp_rejected_before_insufficient_data(rows):
    with pytest.raises(ValueError, match="duplicate observation timestamp"):
        evaluate_last_value_baseline(rows)


@pytest.mark.parametrize("rows", [
    [("2026-12-01", 1), ("2026-12-01T00:00:00Z", 2)],
    [("2026-12-01T00:00:00", 1)],
    [("2026-12-01T00:00:00-00:00", 1)],
    [("2026-02-30", 1)],
    [("2026-1-1", 1)],
    [(None, 1)],
    [(1, 1)],
    [("2026-12-01", True)],
    [("2026-12-01", "1")],
    [("2026-12-01", 10**500)],
    [("2026-12-01T00:00:00.0000001Z", 1)],
])
def test_invalid_timestamp_or_numeric_type_rejected(rows):
    with pytest.raises(ValueError):
        evaluate_last_value_baseline(rows)


def test_timezone_offsets_ordered_by_actual_instant_not_source_label():
    rows = [("2026-12-02T00:00:00Z", 10),
            ("2026-12-02T01:00:00+02:00", 3),
            ("2026-12-02T00:30:00Z", 20)]
    result = evaluate_last_value_baseline(rows, min_train=1)
    assert result.predictions == [(rows[0][0], 3), (rows[2][0], 10)]
    assert result.mae == 8.5


@pytest.mark.parametrize("series", [None, [None], ["ab"], [(1,)], [(1, 2, 3)], [{"time": 1, "value": 2}]])
def test_malformed_series_or_row_has_explicit_failure(series):
    with pytest.raises(ValueError, match="pair"):
        evaluate_last_value_baseline(series)


@pytest.mark.parametrize("day", [datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
                                 datetime(2026, 6, 15, 12, 34, 56, 123456, tzinfo=timezone.utc),
                                 datetime(2026, 12, 31, 23, 59, 59, 999999, tzinfo=timezone.utc)])
@pytest.mark.parametrize("offset_minutes", [-720, -330, 0, 330, 480, 840])
@pytest.mark.parametrize("same_value", [False, True])
def test_utc_aliases_are_duplicate_on_both_equal_and_conflicting_observations(day, offset_minutes, same_value):
    utc = day.isoformat().replace("+00:00", "Z")
    local = day.astimezone(timezone(timedelta(minutes=offset_minutes))).isoformat()
    with pytest.raises(ValueError, match="duplicate observation timestamp"):
        evaluate_last_value_baseline([(utc, 1), (local, 1 if same_value else 2)])

