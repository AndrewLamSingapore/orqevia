"""Offline synthetic forecasting comparison. No live data, model or action authority."""

import hashlib
import json
from datetime import datetime, timedelta, timezone

from app.predictive_intelligence import evaluate_last_value_baseline

SCHEMA = "orqevia.civilian.synthetic-prediction.v1"
TRAIN = 6
FIXTURES = (
    ("constant", (2500, 2500, 2500, 2500, 2500, 2500, 2500, 2500, 2500, 2500)),
    ("linear", (2400, 2410, 2420, 2430, 2440, 2450, 2460, 2470, 2480, 2490)),
    ("reversal", (2400, 2410, 2420, 2430, 2440, 2450, 2440, 2430, 2420, 2410)),
    ("oscillation", (2500, 2520, 2500, 2520, 2500, 2520, 2500, 2520, 2500, 2520)),
)


def fingerprint(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def compare_series(values):
    """Chronological one-step comparison in integer centidegrees; synthetic only."""
    if type(values) not in (tuple, list) or not 10 <= len(values) <= 128:
        raise ValueError("fixture length")
    if any(type(v) is not int or not -1000 <= v <= 10000 for v in values):
        raise ValueError("fixture integer centidegrees required")
    values = tuple(values)
    epoch = datetime(2026, 1, 1, tzinfo=timezone.utc)
    rows = [((epoch + timedelta(minutes=i)).isoformat(), v) for i, v in enumerate(values)]
    baseline = evaluate_last_value_baseline(rows, horizon=1, min_train=TRAIN)
    # Fixed radius from training-only trend residuals. Not a calibrated interval.
    radius = max(abs(values[i] - (2 * values[i - 1] - values[i - 2])) for i in range(2, TRAIN))
    cases = []
    for i in range(TRAIN, len(values)):
        # No current/future target enters either forecast. No fitting on holdout.
        trend = 2 * values[i - 1] - values[i - 2]
        timestamp, persistence = baseline.predictions[i - TRAIN]
        if timestamp != rows[i][0] or baseline.actuals[i - TRAIN] != rows[i] or persistence != values[i - 1]:
            raise ValueError("baseline chronology mismatch")
        cases.append(
            {
                "target_time": timestamp,
                "input_prefix_sha256": fingerprint(values[:i]),
                "persistence": int(persistence),
                "trend": trend,
                "actual": values[i],
                "interval": [trend - radius, trend + radius],
                "covered": trend - radius <= values[i] <= trend + radius,
            }
        )
    n = len(cases)
    base_error = sum(abs(c["persistence"] - c["actual"]) for c in cases)
    trend_error = sum(abs(c["trend"] - c["actual"]) for c in cases)
    return {
        "schema": SCHEMA,
        "unit": "centidegrees_Celsius",
        "horizon_minutes": 1,
        "training_count": TRAIN,
        "holdout_count": n,
        "dataset_sha256": fingerprint({"schema": SCHEMA, "rows": rows}),
        "baseline_mae": base_error / n,
        "trend_mae": trend_error / n,
        "interval_radius": radius,
        "interval_coverage_count": sum(c["covered"] for c in cases),
        "interval_kind": "training_max_residual_not_calibrated",
        "cases": cases,
        "scope": "synthetic_only",
        "decision": "withhold_operational_recommendation",
        "action_authorized": False,
    }


def run_benchmark():
    """Retain each family, including candidate failures; never choose a live model."""
    families = {name: compare_series(values) for name, values in FIXTURES}
    return {
        "schema": SCHEMA,
        "families": families,
        "dataset_sha256": fingerprint({"schema": SCHEMA, "fixtures": FIXTURES}),
        "scope": "synthetic_only",
        "action_authorized": False,
    }


if __name__ == "__main__":
    print(json.dumps(run_benchmark(), sort_keys=True, indent=2, allow_nan=False))
