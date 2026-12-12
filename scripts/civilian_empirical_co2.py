"""Offline external historical CO2 benchmark; no operational authority."""

import csv
import hashlib
import io
import json
import sys
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

METHODS = ("persistence", "trend", "seasonal52")


def evaluate(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("ascii")))
    if reader.fieldnames != ["date", "co2"]:
        raise ValueError("unexpected columns")
    rows = {}
    for row in reader:
        day = datetime.strptime(row["date"], "%Y%m%d").date()
        if day in rows or day.weekday() != 5:
            raise ValueError("duplicate or nonweekly date")
        value = Decimal(row["co2"]) * 10 if row["co2"] else None
        if value is not None and (not value.is_finite() or value != int(value) or not 2000 <= value <= 5000):
            raise ValueError("invalid concentration")
        rows[day] = int(value) if value is not None else None
    windows = {name: [] for name in ("train", "validation", "test")}
    for day, actual in sorted(rows.items()):
        a, b, s = (rows.get(day - timedelta(weeks=lag)) for lag in (1, 2, 52))
        if None in (actual, a, b, s):
            continue
        split = "train" if day.year < 1980 else "validation" if day.year < 1990 else "test"
        windows[split].append((day.isoformat(), actual, (a, 2 * a - b, s)))
    if any(not cases for cases in windows.values()):
        raise ValueError("missing evaluation window")
    errors = {
        split: {name: [abs(actual - p[i]) for _, actual, p in cases] for i, name in enumerate(METHODS)}
        for split, cases in windows.items()
    }
    selected = min(METHODS, key=lambda name: sum(errors["train"][name]))
    radii = {}
    for name in METHODS:
        ordered = sorted(errors["train"][name])
        radii[name] = ordered[(9 * len(ordered) + 9) // 10 - 1]
    metrics = {}
    for split, cases in windows.items():
        metrics[split] = {
            "count": len(cases),
            "first": cases[0][0],
            "last": cases[-1][0],
            "methods": {
                name: {
                    "absolute_error_tenth_ppm": sum(errors[split][name]),
                    "mae_ppm": round(sum(errors[split][name]) / (10 * len(cases)), 6),
                    "coverage_count": sum(e <= radii[name] for e in errors[split][name]),
                }
                for name in METHODS
            },
        }
    return {
        "dataset_sha256": hashlib.sha256(raw).hexdigest(),
        "rows": len(rows),
        "missing": sum(v is None for v in rows.values()),
        "selected_on_train_only": selected,
        "train_radius_tenth_ppm": radii,
        "windows": metrics,
        "action_authorized": False,
        "publication_authorized": False,
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(Path(sys.argv[1]).read_bytes()), indent=2, sort_keys=True))
