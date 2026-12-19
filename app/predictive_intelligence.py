"""Measurable, uncertainty-labelled forecasting baseline.

Only a last-observation baseline is implemented. It is chronological (no
future leakage) and reports MAE plus an explicit validity decision. A forecast
chart or baseline alone is not acceptance evidence.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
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


_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_INSTANT = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}"
    r"(?::[0-9]{2}(?:\.[0-9]{1,6})?)?(?:Z|[+-][0-9]{2}:[0-5][0-9])"
)


def _chronological(series: Iterable[tuple[str, float]]) -> list[tuple[str, float]]:
    """Order explicit date or timezone-aware instant identities, never duplicate time."""
    rows = {}
    precision = None
    try:
        source = iter(series)
    except TypeError:
        raise ValueError("observations must be an iterable of timestamp/value pairs") from None
    for row in source:
        if type(row) not in (list, tuple) or len(row) != 2:
            raise ValueError("each observation must be a timestamp/value pair")
        stamp, value = row
        if type(stamp) is not str:
            raise ValueError("observation timestamp must be explicit ISO text")
        try:
            if _DATE.fullmatch(stamp):
                kind, key = "date", date.fromisoformat(stamp)
            elif _INSTANT.fullmatch(stamp) and not stamp.endswith("-00:00"):
                kind, key = "instant", datetime.fromisoformat(stamp).astimezone(timezone.utc)
            else:
                raise ValueError("unsupported timestamp format")
        except (ValueError, OverflowError):
            raise ValueError("timestamp must be an ISO date or timezone-aware ISO instant") from None
        if precision is not None and kind != precision:
            raise ValueError("mixed date and instant observation precision")
        precision = kind
        if key in rows:
            raise ValueError("duplicate observation timestamp")
        if type(value) not in (int, float):
            raise ValueError("observations must be finite numeric values")
        try:
            numeric = float(value)
        except OverflowError:
            raise ValueError("observations must be finite numeric values") from None
        if not math.isfinite(numeric):
            raise ValueError("observations must be finite")
        rows[key] = (stamp, numeric)
    # Keep original source labels; normalized identity is for ordering only.
    return [rows[key] for key in sorted(rows)]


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
    rows = _chronological(series)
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
