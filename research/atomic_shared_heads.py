"""Offline comparison of shared tiny neural weights versus separate specialists.

Synthetic calibration only. No runtime registration, network or action authority.
Shared representation is deliberately favored by the generated target family;
a negative result is retained, and a positive result is not real-world evidence.
"""

import json
import math
import random
import statistics
import time

import torch
from torch import nn

TRAIN_GROUPS = (211, 223, 227, 229, 233, 239)
VALIDATION_GROUPS = (241, 251, 257)
TEST_GROUPS = (263, 269, 271, 277)
SEEDS = (17, 31, 53)
WIDTHS = (2, 4, 8)
TASKS = ("calibration_a", "calibration_b", "calibration_c")


def group(seed):
    rng = random.Random(seed)
    rows, labels = [], []
    bias = [rng.uniform(-0.04, 0.04) for _ in TASKS]
    for index in range(48):
        x = -2 + 4 * (index + rng.random()) / 48
        u, v = math.tanh(1.3 * x), math.tanh(0.4 - 0.8 * x)
        rows.append([x])
        labels.append(
            [
                a + b + rng.gauss(0, 0.015)
                for a, b in zip((0.7 * u + 0.2 * v, -0.3 * u + 0.9 * v, 0.5 * u - 0.6 * v), bias, strict=True)
            ]
        )
    return rows, labels


def dataset(seeds):
    x, y = [], []
    for seed in seeds:
        rows, labels = group(seed)
        x.extend(rows)
        y.extend(labels)
    return torch.tensor(x), torch.tensor(y)


class Shared(nn.Module):
    def __init__(self, width):
        super().__init__()
        self.encoder = nn.Sequential(nn.Linear(1, width), nn.Tanh())
        self.heads = nn.ModuleList(nn.Linear(width, 1) for _ in TASKS)

    def forward(self, x):
        hidden = self.encoder(x)
        return torch.cat([head(hidden) for head in self.heads], dim=1)

    def one(self, x, index):
        return self.heads[index](self.encoder(x))


class Separate(nn.Module):
    def __init__(self, width):
        super().__init__()
        self.models = nn.ModuleList(nn.Sequential(nn.Linear(1, width), nn.Tanh(), nn.Linear(width, 1)) for _ in TASKS)

    def forward(self, x):
        return torch.cat([model(x) for model in self.models], dim=1)

    def one(self, x, index):
        return self.models[index](x)


def fit(cls, width, seed, train_x, train_y, val_x, val_y):
    torch.manual_seed(seed)
    model = cls(width)
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.03)
    started = time.perf_counter()
    for _ in range(350):
        optimizer.zero_grad()
        loss = (model(train_x) - train_y).square().mean()
        loss.backward()
        optimizer.step()
    model.eval()
    with torch.inference_mode():
        validation = (model(val_x) - val_y).abs().mean(dim=0).tolist()
    return model, {
        "width": width,
        "seed": seed,
        "parameters": sum(p.numel() for p in model.parameters()),
        "validation_mae": validation,
        "training_ms": (time.perf_counter() - started) * 1000,
    }


def timing(model, x):
    single, all_tasks = [], []
    with torch.inference_mode():
        for _ in range(5):
            start = time.perf_counter_ns()
            for row in x:
                model.one(row.unsqueeze(0), 0)
            single.append((time.perf_counter_ns() - start) / len(x))
            start = time.perf_counter_ns()
            for row in x:
                model(row.unsqueeze(0))
            all_tasks.append((time.perf_counter_ns() - start) / len(x))
    return {"single_task_median_ns": statistics.median(single), "all_tasks_median_ns": statistics.median(all_tasks)}


def table(train_x, train_y, knots=16):
    bins = [[] for _ in range(knots)]
    for x, y in zip(train_x.tolist(), train_y.tolist(), strict=True):
        bins[min(knots - 1, max(0, int((x[0] + 2) * knots / 4)))].append((x[0], y))
    points = [
        (statistics.mean(row[0] for row in b), [statistics.mean(row[1][i] for row in b) for i in range(len(TASKS))])
        for b in bins
    ]

    def predict(xs):
        out = []
        for row in xs.tolist():
            x = row[0]
            i = next((i for i in range(1, len(points)) if x <= points[i][0]), len(points) - 1)
            a, b = points[i - 1], points[i]
            f = (x - a[0]) / (b[0] - a[0])
            out.append([p + f * (q - p) for p, q in zip(a[1], b[1], strict=True)])
        return torch.tensor(out)

    return predict


def benchmark():
    torch.set_num_threads(2)
    assert len(set(TRAIN_GROUPS + VALIDATION_GROUPS + TEST_GROUPS)) == len(
        TRAIN_GROUPS + VALIDATION_GROUPS + TEST_GROUPS
    )
    train_x, train_y = dataset(TRAIN_GROUPS)
    val_x, val_y = dataset(VALIDATION_GROUPS)
    models, diagnostics = {}, []
    for name, cls in (("shared", Shared), ("separate", Separate)):
        for width in WIDTHS:
            for seed in SEEDS:
                model, result = fit(cls, width, seed, train_x, train_y, val_x, val_y)
                models[name, width, seed] = model
                diagnostics.append({"kind": name, **result})
    # Freeze architecture selection using validation only, by mean MAE across tasks and seeds.
    selected = {}
    for name in ("shared", "separate"):
        scores = {
            width: statistics.mean(
                v for d in diagnostics if d["kind"] == name and d["width"] == width for v in d["validation_mae"]
            )
            for width in WIDTHS
        }
        selected[name] = min(width for width in WIDTHS if scores[width] <= 1.05 * min(scores.values()))
    controls = {n: table(train_x, train_y, n) for n in (4, 8, 16, 24, 32)}
    val_scores = {n: float((fn(val_x) - val_y).abs().mean()) for n, fn in controls.items()}
    control = min(val_scores, key=val_scores.get)
    test_x, test_y = dataset(TEST_GROUPS)
    comparator = (controls[control](test_x) - test_y).abs().mean(dim=0).tolist()
    group_controls = []
    for group_seed in TEST_GROUPS:
        x, y = dataset((group_seed,))
        group_controls.append((controls[control](x) - y).abs().mean(dim=0).tolist())
    results = []
    with torch.inference_mode():
        for seed in SEEDS:
            shared, separate = (models[name, selected[name], seed] for name in ("shared", "separate"))
            a, b = (model(test_x) for model in (shared, separate))
            # Single-task dispatch must equal the corresponding joint output.
            for index in range(len(TASKS)):
                assert torch.allclose(shared.one(test_x, index), a[:, index : index + 1], atol=1e-7, rtol=1e-6)
            ae, be = ((prediction - test_y).abs().mean(dim=0).tolist() for prediction in (a, b))
            counts = [sum(p.numel() for p in model.parameters()) for model in (shared, separate)]
            groups = []
            for group_seed, table_mae in zip(TEST_GROUPS, group_controls, strict=True):
                x, y = dataset((group_seed,))
                sa, sb = ((model(x) - y).abs().mean(dim=0).tolist() for model in (shared, separate))
                groups.append({"seed": group_seed, "shared_mae": sa, "separate_mae": sb, "table_mae": table_mae})
            st, bt = timing(shared, test_x), timing(separate, test_x)
            gates = {
                "fewer_total_parameters": counts[0] < counts[1],
                "each_task_noninferior_5pct": all(x <= 1.05 * y for x, y in zip(ae, be, strict=True)),
                "each_group_task_noninferior_5pct": all(
                    x <= 1.05 * y for g in groups for x, y in zip(g["shared_mae"], g["separate_mae"], strict=True)
                ),
                "each_task_beats_table_10pct": all(x <= 0.9 * y for x, y in zip(ae, comparator, strict=True)),
                "all_task_latency_not_slower": st["all_tasks_median_ns"] <= bt["all_tasks_median_ns"],
                "single_task_latency_not_slower": st["single_task_median_ns"] <= bt["single_task_median_ns"],
            }
            results.append(
                {
                    "seed": seed,
                    "shared_mae": ae,
                    "separate_mae": be,
                    "shared_parameters": counts[0],
                    "separate_parameters": counts[1],
                    "shared_fp32_weight_bytes": 4 * counts[0],
                    "separate_fp32_weight_bytes": 4 * counts[1],
                    "groups": groups,
                    "shared_timing": st,
                    "separate_timing": bt,
                    "gates": gates,
                }
            )
    return {
        "scope": "authored synthetic shared-function family; no independent blind test",
        "production_qualified": False,
        "action_authorized": False,
        "tasks": TASKS,
        "groups": {"train": TRAIN_GROUPS, "validation": VALIDATION_GROUPS, "test": TEST_GROUPS},
        "diagnostics": diagnostics,
        "selected_width": selected,
        "table_knots": control,
        "table_validation_mae": val_scores,
        "table_test_mae": comparator,
        "results": results,
        "all_research_gates": all(all(r["gates"].values()) for r in results),
        "limitations": "Raw parameter storage only; PyTorch warm timing excludes routing, loading, memory and energy. Generated functions favor sharing. No deployment or specialist authority.",
    }


if __name__ == "__main__":
    print(json.dumps(benchmark(), sort_keys=True, allow_nan=False))
