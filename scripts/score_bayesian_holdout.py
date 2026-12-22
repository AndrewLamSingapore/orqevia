"""Offline scoring of frozen forecasts against separately supplied outcomes."""

import argparse
import hashlib
import json
import math
import sys
from datetime import datetime
from pathlib import Path

# Preserve direct CLI execution from any working directory.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.deterministic_ops import parse_strict_json as strict_json
from app.metacognition import brier_score, logarithmic_loss


def timestamp(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timezone required")
    return parsed


def probability(value):
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise ValueError("Invalid probability")
    return float(value)


def indexed(rows):
    if not isinstance(rows, list):
        raise ValueError("Evidence must be a JSON array")
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Evidence row must be an object")
        key = row["id"]
        if not isinstance(key, str) or not key.strip() or key != key.strip() or key in result:
            raise ValueError("Invalid or duplicate case ID")
        result[key] = row
    return result


def score(forecasts, outcomes, cutoff):
    predictions, labels = indexed(forecasts), indexed(outcomes)
    if not predictions or predictions.keys() != labels.keys():
        raise ValueError("Exact nonempty forecast/outcome join required")
    rows = []
    for key, forecast in predictions.items():
        label = labels[key]
        if not timestamp(forecast["issued_at"]) <= cutoff < timestamp(label["resolved_at"]):
            raise ValueError("Forecast/outcome temporal boundary violated")
        if type(label["outcome"]) is not bool:
            raise ValueError("Boolean outcome required")
        rows.append((probability(forecast["posterior"]), probability(forecast["baseline"]), label["outcome"]))

    def metrics(column):
        pairs = [(row[column], row[2]) for row in rows]
        loss = logarithmic_loss(pairs)
        bins = []
        for index in range(10):
            group = [(p, y) for p, y in pairs if min(int(p * 10), 9) == index]
            bins.append(
                {
                    "bin": index,
                    "count": len(group),
                    "mean_prediction": math.fsum(p for p, _ in group) / len(group) if group else None,
                    "observed_rate": sum(y for _, y in group) / len(group) if group else None,
                }
            )
        return {
            "brier": brier_score(pairs),
            "log_loss": loss if math.isfinite(loss) else None,
            "infinite_log_loss": not math.isfinite(loss),
            "bins": bins,
        }

    return {"count": len(rows), "posterior": metrics(0), "baseline": metrics(1), "independent_acceptance": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("forecasts", type=Path)
    parser.add_argument("outcomes", type=Path)
    parser.add_argument("--forecast-sha256", required=True)
    parser.add_argument("--cutoff", required=True)
    args = parser.parse_args()
    raw = args.forecasts.read_bytes()
    if hashlib.sha256(raw).hexdigest() != args.forecast_sha256:
        raise ValueError("Frozen forecast digest mismatch")
    labels = args.outcomes.read_bytes()
    report = score(strict_json(raw), strict_json(labels), timestamp(args.cutoff))
    report.update(
        forecast_sha256=args.forecast_sha256, outcome_sha256=hashlib.sha256(labels).hexdigest(), cutoff=args.cutoff
    )
    print(json.dumps(report, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
