"""Measurable, uncertainty-labelled forecasting baseline.

Only a last-observation baseline is implemented. It is chronological (no
future leakage) and reports MAE plus an explicit validity decision. A forecast
chart or baseline alone is not acceptance evidence.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class Forecast:
    horizon: int
    method: str
    predictions: list[tuple[str, float]]
    actuals: list[tuple[str, float]]
    mae: float | None
    justified: bool
    reason: str


def _chronological(series: list[tuple[str, float]]) -> list[tuple[str, float]]:
    return sorted(series, key=lambda pair: pair[0])


def evaluate_last_value_baseline(
    series: Iterable[tuple[str, float]],
    *,
    horizon: int = 1,
    min_train: int = 5,
) -> Forecast:
    """Evaluate a one-step-persist baseline over held-out chronological pairs."""
    if type(horizon) is not int or horizon < 1:
        raise ValueError("horizon must be a positive integer")
    if type(min_train) is not int or min_train < 1:
        raise ValueError("min_train must be a positive integer")
    rows = _chronological([(str(t), float(v)) for t, v in series])
    if any(not math.isfinite(value) for _, value in rows):
        raise ValueError("observations must be finite")
    if len(rows) < min_train + horizon:
        return Forecast(
            horizon=horizon,
            method="last_value_baseline",
            predictions=[],
            actuals=[],
            mae=None,
            justified=False,
            reason=f"insufficient data: {len(rows)} < {min_train + horizon}",
        )
    predictions: list[tuple[str, float]] = []
    actuals: list[tuple[str, float]] = []
    errors: list[float] = []
    for index in range(min_train, len(rows) - horizon + 1):
        baseline = rows[index - 1][1]
        target_time, target = rows[index + horizon - 1]
        predictions.append((target_time, baseline))
        actuals.append((target_time, target))
        error = abs(baseline - target)
        if not math.isfinite(error):
            raise ValueError("forecast error exceeds finite numeric range")
        errors.append(error)
    mae = sum(error / len(errors) for error in errors) if errors else None
    if mae is not None and not math.isfinite(mae):
        raise ValueError("mean error exceeds finite numeric range")
    return Forecast(
        horizon=horizon,
        method="last_value_baseline",
        predictions=predictions,
        actuals=actuals,
        mae=mae,
        justified=True,
        reason="chronological hold-out evaluation completed",
    )
