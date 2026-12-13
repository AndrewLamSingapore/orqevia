"""Prospective v2 synthetic calibration: smallest sufficient model versus tuned tables.

Uses fresh grouped fixtures, multiple training seeds and validation-only model
selection. No production authority, physical sensor evidence or blind test.
Preserve v1 benchmark and its failed improvement gate unchanged.
"""

import json
import math
import statistics
import time

from app.mlp_fabric import MLPConfig, train_candidate, validate_artifact
from scripts.benchmark_tiny_calibration import group, predict, errors, mae, fit_controls

TRAIN = (103, 107, 109, 113, 127, 131)
VALIDATION = (137, 139, 149, 151)
TEST = (157, 163, 167, 173)
TRAINING_SEEDS = (19, 29, 43)
WIDTHS = (1, 2, 4, 8)
KNOT_COUNTS = (4, 8, 16, 24, 32)


def combine(groups):
    rows, labels = [], []
    for seed in groups:
        x, y = group(seed)
        rows.extend(x)
        labels.extend(y)
    return rows, labels


def table_fit(rows, labels, count):
    bins = [[] for _ in range(count)]
    for row, label in zip(rows, labels, strict=True):
        x = row["reading"]
        bins[min(count - 1, max(0, int((x + 2) * count / 4)))].append((x, label))
    if any(not bucket for bucket in bins):
        raise ValueError("Empty calibration bin")
    knots = [(statistics.mean(x for x, _ in b), statistics.mean(y for _, y in b)) for b in bins]

    def infer(row):
        x = row["reading"]
        index = next((i for i in range(1, len(knots)) if x <= knots[i][0]), len(knots) - 1)
        a, b = knots[index - 1], knots[index]
        return a[1] + (x - a[0]) * (b[1] - a[1]) / (b[0] - a[0])

    return infer, len(json.dumps(knots, separators=(",", ":"), allow_nan=False).encode())


def timing(fn, rows):
    samples = []
    for _ in range(5):
        start = time.perf_counter_ns()
        for row in rows:
            fn(row)
        samples.append((time.perf_counter_ns() - start) / len(rows))
    return statistics.median(samples)


def benchmark():
    assert len(set(TRAIN + VALIDATION + TEST)) == len(TRAIN + VALIDATION + TEST)
    train_x, train_y = combine(TRAIN)
    val_x, val_y = combine(VALIDATION)
    controls = fit_controls(train_x, train_y)
    control_bytes = {}
    for count in KNOT_COUNTS:
        name = f"table_{count}"
        controls[name], control_bytes[name] = table_fit(train_x, train_y, count)
    control_val = {name: mae(fn, val_x, val_y) for name, fn in controls.items()}
    selected_control = min(control_val, key=lambda name: (control_val[name], name))
    comparator = controls[selected_control]
    models, diagnostic, rejected = {}, {}, []
    for width in WIDTHS:
        for seed in TRAINING_SEEDS:
            started = time.perf_counter()
            try:
                model = train_candidate(
                    MLPConfig("regression", ("reading",), hidden_layers=(width,), seed=seed, epochs=250),
                    train_x,
                    train_y,
                    dataset_reference="fictional:grouped-sensor-calibration-v2",
                )
            except ValueError as error:
                if str(error) != "training compute budget exceeded":
                    raise
                rejected.append({"width": width, "seed": seed, "reason": "training compute budget exceeded"})
                continue
            elapsed_ms = (time.perf_counter() - started) * 1000
            validate_artifact(model)
            assert model["approval_state"] == "CANDIDATE"
            key = (width, seed)
            models[key] = model
            diagnostic[key] = {
                "width": width,
                "seed": seed,
                "parameters": 3 * width + 1,
                "validation_mae": mae(lambda row: predict(model, row), val_x, val_y),
                "artifact_bytes": len(json.dumps(model, sort_keys=True, allow_nan=False).encode()),
                "artifact_sha256": model["model_artifact_hash"],
                "training_ms": elapsed_ms,
            }
    eligible = [w for w in WIDTHS if all((w, seed) in models for seed in TRAINING_SEEDS)]
    mean_val = {w: statistics.mean(diagnostic[w, s]["validation_mae"] for s in TRAINING_SEEDS) for w in eligible}
    if not eligible:
        raise RuntimeError("No predeclared calibration candidate fits the compute budget")
    selected_width = min(w for w in eligible if mean_val[w] <= 1.05 * min(mean_val.values()))
    # The test rows are not constructed until selection is frozen.
    test_x, test_y = combine(TEST)
    control_test = {name: mae(fn, test_x, test_y) for name, fn in controls.items()}
    baseline_ns = timing(comparator, test_x)
    results = []
    for seed in TRAINING_SEEDS:
        model = models[selected_width, seed]

        def candidate(row):
            return predict(model, row)

        val_errors = sorted(errors(candidate, val_x, val_y))
        radius = val_errors[math.ceil(0.9 * len(val_errors)) - 1]
        test_errors = errors(candidate, test_x, test_y)
        test_mae = statistics.mean(test_errors)
        groups = []
        for group_seed in TEST:
            x, y = group(group_seed)
            groups.append(
                {"seed": group_seed, "candidate_mae": mae(candidate, x, y), "control_mae": mae(comparator, x, y)}
            )
        coverage = sum(error <= radius for error in test_errors) / len(test_errors)
        candidate_ns = timing(candidate, test_x)
        gates = {
            "mae_improvement_10pct": test_mae <= 0.9 * control_test[selected_control],
            "no_group_regression": all(g["candidate_mae"] <= g["control_mae"] for g in groups),
            "interval_empirical_coverage_90pct": coverage >= 0.9,
            "warm_latency_not_slower": candidate_ns <= baseline_ns,
        }
        results.append(
            {
                "seed": seed,
                "mae": test_mae,
                "groups": groups,
                "validation_radius": radius,
                "test_empirical_coverage": coverage,
                "warm_prediction_median_ns": candidate_ns,
                "gates": gates,
            }
        )
    return {
        "scope": "synthetic calibration v2; fresh generated groups, not independently authored",
        "production_qualified": False,
        "action_authorized": False,
        "groups": {"train": TRAIN, "validation": VALIDATION, "test": TEST},
        "training_seeds": TRAINING_SEEDS,
        "selection": "smallest width within 5% of best mean validation MAE",
        "candidate_diagnostics": list(diagnostic.values()),
        "budget_rejections": rejected,
        "all_predeclared_candidates_executed": not rejected,
        "mean_validation_mae": mean_val,
        "control_validation_mae": control_val,
        "control_test_mae": control_test,
        "table_serialized_knot_bytes": control_bytes,
        "selected_control": selected_control,
        "selected_width": selected_width,
        "selected_parameter_count": 3 * selected_width + 1,
        "control_warm_prediction_median_ns": baseline_ns,
        "test_results": results,
        "all_research_gates": not rejected and all(all(row["gates"].values()) for row in results),
        "limitations": "Generated calibration function; no blind test, physical observations, cold load, RSS or energy measurement. Warm prediction includes preprocessing but excludes training and runtime admission. Table knot bytes and full model JSON are not equivalent package scopes. Timing is diagnostic, shared-runner noise possible.",
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), sort_keys=True, allow_nan=False))
