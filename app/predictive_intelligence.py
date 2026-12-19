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
from decimal import Decimal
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

def forecast_annual_rate(series, target_year):
    """Fixed persistence method, horizon-matched calibration and untouched holdout.

    The residual band is descriptive, not a probability guarantee for dependent
    annual data or revised vintages. No model is selected on holdout outcomes.
    """
    rows = _chronological(series)
    if type(target_year) is not int or not 25 <= len(rows) <= 100:
        raise ValueError("25 to 100 annual estimates and integer target required")
    years = [date.fromisoformat(stamp).year for stamp, _ in rows]
    if (any(stamp != f"{year:04d}-01-01" for (stamp, _), year in zip(rows, years))
            or years != list(range(years[0], years[-1] + 1))
            or any(not 0 <= value <= 100 for _, value in rows)):
        raise ValueError("contiguous annual percentage estimates required")
    horizon = target_year - years[-1]
    if not 1 <= horizon <= 3:
        raise ValueError("forecast horizon must be one to three years")
    evaluation = evaluate_last_value_baseline(rows, horizon=horizon, min_train=5)
    errors = [abs(Decimal(str(p[1])) - Decimal(str(a[1])))
              for p, a in zip(evaluation.predictions, evaluation.actuals)]
    calibration, holdout = errors[:-(10 + horizon - 1)], errors[-10:]
    if len(calibration) < 8:
        raise ValueError("insufficient nonoverlapping calibration targets")
    radius = sorted(calibration)[(4 * (len(calibration) + 1) + 4) // 5 - 1]
    covered = sum(error <= radius for error in holdout)
    values = [Decimal(str(value)) for _, value in rows]
    point = values[-1]
    drift = []
    for i in range(len(values) - 10, len(values)):
        origin = i - horizon
        candidate = values[origin] + horizon * (values[origin] - values[0]) / origin
        drift.append(abs(values[i] - min(Decimal(100), max(Decimal(0), candidate))))
    return {
        "method": "annual_rate_persistence_v1", "target_year": target_year,
        "historical_cutoff": years[-1], "horizon_years": horizon,
        "point_percent": float(point), "empirical_lower_percent": float(max(Decimal(0), point - radius)),
        "empirical_upper_percent": float(min(Decimal(100), point + radius)),
        "empirical_radius_pp": float(radius), "descriptive_coverage_target": 0.8,
        "calibration_count": len(calibration),
        "calibration_last_target": int(evaluation.actuals[len(calibration) - 1][0][:4]),
        "holdout_first_target": int(evaluation.actuals[-10][0][:4]),
        "holdout_count": 10, "holdout_coverage_count": covered,
        "holdout_mae_pp": float(sum(holdout) / 10),
        "drift_comparator_holdout_mae_pp": float(sum(drift) / 10),
        "historical_gate": "PASS" if covered >= 8 else "FAIL",
        "future_accuracy": "NOT_COMPARED", "probability_guarantee": False,
    }
