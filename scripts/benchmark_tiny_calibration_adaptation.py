"""Fresh grouped calibration with eight labeled support points per sensor."""

import json
import math
import statistics
import time

from app.mlp_fabric import MLPConfig, train_candidate, validate_artifact
from scripts.benchmark_tiny_calibration import combine, errors, fit_controls, group, predict

TRAIN = (101, 103, 107, 109)
VALIDATION = (113, 127, 131)
TEST = (137, 139, 149, 151)
WIDTHS = (1, 2, 4, 8)
SUPPORT = tuple(range(0, 48, 6))


def partition(seed):
    rows, labels = group(seed)
    assert len(rows) == len(labels) == 48
    support = set(SUPPORT)
    return (
        [row for i, row in enumerate(rows) if i in support],
        [y for i, y in enumerate(labels) if i in support],
        [row for i, row in enumerate(rows) if i not in support],
        [y for i, y in enumerate(labels) if i not in support],
    )


def dense_interpolation(rows, labels):
    """Sixteen equally spaced bins, fitted only on development groups."""
    bins = [[] for _ in range(16)]
    for row, label in zip(rows, labels):
        x = row["reading"]
        bins[min(15, max(0, int((x + 2) * 4)))].append((x, label))
    knots = [(statistics.mean(x for x, _ in b), statistics.mean(y for _, y in b)) for b in bins]

    def predict_row(row):
        x = row["reading"]
        index = next((i for i in range(1, len(knots)) if x <= knots[i][0]), len(knots) - 1)
        a, b = knots[index - 1], knots[index]
        return a[1] + (x - a[0]) * (b[1] - a[1]) / (b[0] - a[0])

    return predict_row


def adapted(fn, rows, labels, mode):
    residuals = [label - fn(row) for row, label in zip(rows, labels)]
    offset = {"none": lambda _: 0.0, "mean": statistics.mean, "median": statistics.median}[mode](residuals)
    return lambda row: fn(row) + offset


def evaluate(fn, mode, seeds):
    groups = []
    residuals = []
    for seed in seeds:
        sx, sy, qx, qy = partition(seed)
        calibrated = adapted(fn, sx, sy, mode)
        observed = errors(calibrated, qx, qy)
        residuals.extend(observed)
        groups.append({"seed": seed, "mae": statistics.mean(observed), "queries": len(qx)})
    return statistics.mean(residuals), groups, residuals


def warm_timing(fn, mode, seed):
    sx, sy, qx, _ = partition(seed)
    times = []
    for _ in range(5):
        started = time.perf_counter_ns()
        for _ in range(20):
            calibrated = adapted(fn, sx, sy, mode)
            for row in qx:
                if not math.isfinite(calibrated(row)):
                    raise ValueError("nonfinite output")
        times.append((time.perf_counter_ns() - started) / (20 * len(qx)) / 1000)
    return statistics.median(times)


def benchmark():
    assert len(set(TRAIN + VALIDATION + TEST)) == len(TRAIN + VALIDATION + TEST)
    assert not set(TRAIN + VALIDATION + TEST).intersection({11, 23, 37, 41, 53, 67, 79, 97})
    x, y = combine(TRAIN)
    controls = fit_controls(x, y)
    controls["sixteen_knot_interpolation"] = dense_interpolation(x, y)
    modes = ("none", "mean", "median")
    control_validation = {
        (name, mode): evaluate(fn, mode, VALIDATION)[0] for name, fn in controls.items() for mode in modes
    }
    control_name, control_mode = min(control_validation, key=control_validation.get)
    models = {}
    diagnostics = []
    for width in WIDTHS:
        model = train_candidate(
            MLPConfig("regression", ("reading",), hidden_layers=(width,), seed=19, epochs=250),
            x,
            y,
            dataset_reference="fictional:grouped-sensor-calibration-adaptation-v2",
        )
        validate_artifact(model)
        assert model["approval_state"] == "CANDIDATE"
        models[width] = model
        for mode in modes:
            validation_mae = evaluate(lambda row: predict(model, row), mode, VALIDATION)[0]
            diagnostics.append(
                {"width": width, "mode": mode, "validation_mae": validation_mae, "parameters": 3 * width + 1}
            )
    best_mae = min(row["validation_mae"] for row in diagnostics)
    selected = min(
        (row for row in diagnostics if row["validation_mae"] <= 1.05 * best_mae),
        key=lambda row: (row["width"], row["validation_mae"]),
    )
    model = models[selected["width"]]
    mode = selected["mode"]

    def neural(row):
        return predict(model, row)

    control = controls[control_name]
    # Freeze the selected methods and the radius before generating test queries.
    _, _, residuals = evaluate(neural, mode, VALIDATION)
    residuals.sort()
    radius = residuals[math.ceil(0.9 * len(residuals)) - 1]
    candidate_mae, candidate_groups, test_errors = evaluate(neural, mode, TEST)
    control_mae, control_groups, _ = evaluate(control, control_mode, TEST)
    coverage = sum(error <= radius for error in test_errors) / len(test_errors)
    gates = {
        "mae_improvement_10pct": candidate_mae <= 0.9 * control_mae,
        "no_group_regression": all(a["mae"] <= b["mae"] for a, b in zip(candidate_groups, control_groups)),
        "interval_empirical_coverage_90pct": coverage >= 0.9,
    }
    return {
        "scope": "fictional new sensor batches with eight labeled support points per batch",
        "production_qualified": False,
        "action_authorized": False,
        "seeds": {"training": TRAIN, "validation": VALIDATION, "test": TEST},
        "support_indices": SUPPORT,
        "selection": "smallest width within 5% of best validation error; controls selected on validation",
        "selected": selected,
        "candidate_artifact_hash": model["model_artifact_hash"],
        "candidate_diagnostics": diagnostics,
        "control_validation": [
            {"name": name, "mode": adaptation, "mae": value}
            for (name, adaptation), value in control_validation.items()
        ],
        "selected_control": {"name": control_name, "mode": control_mode},
        "test_candidate_mae": candidate_mae,
        "test_control_mae": control_mae,
        "test_candidate_groups": candidate_groups,
        "test_control_groups": control_groups,
        "test_uncalibrated_candidate_mae": evaluate(neural, "none", TEST)[0],
        "test_uncalibrated_control_mae": evaluate(control, "none", TEST)[0],
        "validation_residual_radius": radius,
        "test_empirical_coverage": coverage,
        "warm_candidate_us_per_query": warm_timing(neural, mode, VALIDATION[0]),
        "warm_control_us_per_query": warm_timing(control, control_mode, VALIDATION[0]),
        "timing_scope": "local warm computation including support offset fit; excludes loading and deployment",
        "research_gates": gates,
        "all_research_gates": all(gates.values()),
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), sort_keys=True, allow_nan=False))
