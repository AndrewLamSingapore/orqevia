"""Offline grouped sensor-calibration comparison; no runtime authority."""

import json
import math
import random
import statistics
import time

from app.mlp_fabric import MLPConfig, train_candidate, validate_artifact

WIDTHS = (1, 2, 4, 8)
TRAIN = (11, 23, 37, 41)
VALIDATION = (53, 67)
TEST = (79, 97)
POINTS = 48


def group(seed):
    """Fictional sensor batches with independently seeded noise and bias."""
    rng = random.Random(seed)
    bias = rng.uniform(-0.12, 0.12)
    rows = []
    labels = []
    for index in range(POINTS):
        x = -2 + 4 * (index + rng.random()) / POINTS
        rows.append({"reading": x})
        labels.append(0.35 * x + 0.7 * math.tanh(1.8 * x) + bias + rng.gauss(0, 0.035))
    return rows, labels


def combine(groups):
    rows, labels = [], []
    for seed in groups:
        x, y = group(seed)
        rows.extend(x)
        labels.extend(y)
    return rows, labels


def predict(model, row):
    """Independent candidate-only numerical forward pass, never registration."""
    prep = model["preprocessing"]
    values = [(row["reading"] - prep["mean"][0]) / prep["scale"][0]]
    for index, layer in enumerate(model["weights"]):
        values = [
            sum(a * b for a, b in zip(weights, values)) + bias
            for weights, bias in zip(layer["weights"], layer["biases"])
        ]
        if index < len(model["weights"]) - 1:
            values = [math.tanh(value) for value in values]
    return values[0]


def fit_controls(rows, labels):
    xs = [row["reading"] for row in rows]
    mx, my = statistics.mean(xs), statistics.mean(labels)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, labels)) / sum((x - mx) ** 2 for x in xs)
    intercept = my - slope * mx
    bins = [[] for _ in range(8)]
    for x, y in zip(xs, labels):
        bins[min(7, max(0, int((x + 2) * 2)))].append((x, y))
    knots = [(statistics.mean(x for x, _ in b), statistics.mean(y for _, y in b)) for b in bins]

    def lookup(row):
        x = row["reading"]
        index = next((i for i in range(1, len(knots)) if x <= knots[i][0]), len(knots) - 1)
        a, b = knots[index - 1], knots[index]
        return a[1] + (x - a[0]) * (b[1] - a[1]) / (b[0] - a[0])

    return {
        "mean": lambda row: my,
        "linear": lambda row: slope * row["reading"] + intercept,
        "eight_knot_interpolation": lookup,
    }


def errors(predictor, rows, labels):
    result = [abs(predictor(row) - label) for row, label in zip(rows, labels)]
    if not all(math.isfinite(value) for value in result):
        raise ValueError("nonfinite candidate error")
    return result


def mae(predictor, rows, labels):
    return statistics.mean(errors(predictor, rows, labels))


def benchmark():
    assert len(set(TRAIN + VALIDATION + TEST)) == len(TRAIN + VALIDATION + TEST)
    train_x, train_y = combine(TRAIN)
    val_x, val_y = combine(VALIDATION)
    controls = fit_controls(train_x, train_y)
    control_validation = {name: mae(fn, val_x, val_y) for name, fn in controls.items()}
    best_control = min(control_validation, key=control_validation.get)
    candidates = {}
    diagnostics = {}
    for width in WIDTHS:
        started = time.perf_counter()
        model = train_candidate(
            MLPConfig("regression", ("reading",), hidden_layers=(width,), seed=19, epochs=250),
            train_x,
            train_y,
            dataset_reference="fictional:grouped-sensor-calibration-v1",
        )
        validate_artifact(model)
        assert model["approval_state"] == "CANDIDATE"
        candidates[width] = model
        diagnostics[width] = {
            "parameters_including_bias": 3 * width + 1,
            "validation_mae": mae(lambda row: predict(model, row), val_x, val_y),
            "candidate_preparation_ms": (time.perf_counter() - started) * 1000,
            "artifact_bytes": len(json.dumps(model, sort_keys=True, allow_nan=False).encode()),
            "artifact_hash": model["model_artifact_hash"],
        }
    best_mae = min(item["validation_mae"] for item in diagnostics.values())
    width = min(w for w in WIDTHS if diagnostics[w]["validation_mae"] <= 1.05 * best_mae)
    chosen = candidates[width]

    def candidate(row):
        return predict(chosen, row)

    # Fixed validation-derived radius, not a claimed calibrated confidence interval.
    residuals = sorted(errors(candidate, val_x, val_y))
    radius = residuals[math.ceil(0.9 * len(residuals)) - 1]
    test_x, test_y = combine(TEST)
    test_errors = errors(candidate, test_x, test_y)
    baseline_test = {name: mae(fn, test_x, test_y) for name, fn in controls.items()}
    candidate_mae = statistics.mean(test_errors)
    groups = []
    for seed in TEST:
        x, y = group(seed)
        groups.append(
            {
                "seed": seed,
                "candidate_mae": mae(candidate, x, y),
                "control_mae": mae(controls[best_control], x, y),
            }
        )
    coverage = sum(error <= radius for error in test_errors) / len(test_errors)
    gates = {
        "mae_improvement_10pct": candidate_mae <= 0.9 * baseline_test[best_control],
        "no_group_regression": all(g["candidate_mae"] <= g["control_mae"] for g in groups),
        "interval_empirical_coverage_90pct": coverage >= 0.9,
    }
    return {
        "scope": "synthetic grouped calibration, not physical sensor validation",
        "production_qualified": False,
        "action_authorized": False,
        "group_seeds": {"training": TRAIN, "validation": VALIDATION, "test": TEST},
        "points_per_group": POINTS,
        "candidate_diagnostics": diagnostics,
        "selected_width": width,
        "selection": "smallest candidate within 5% of best external validation MAE",
        "selected_test_mae": candidate_mae,
        "control_validation_mae": control_validation,
        "control_test_mae": baseline_test,
        "selected_control": best_control,
        "test_groups": groups,
        "validation_residual_radius": radius,
        "test_empirical_coverage": coverage,
        "research_gates": gates,
        "all_research_gates": all(gates.values()),
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), sort_keys=True, allow_nan=False))
