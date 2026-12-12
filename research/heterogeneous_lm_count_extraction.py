"""Numerical extraction diagnostics with held-out templates and lexical control."""

import importlib.util
import json
import re
from pathlib import Path

import torch

spec = importlib.util.spec_from_file_location(
    "diagnostics", Path(__file__).with_name("heterogeneous_lm_readout_diagnostics.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing readout diagnostics")
diag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diag)
v3, v1 = diag.v3, diag.v1

WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight")
TRAIN_OBJECTS = ("ribbon", "button", "tube", "cardboard sheet", "bead", "tile")
VAL_OBJECTS = ("screw", "pebble", "envelope", "disk")
TEST_OBJECTS = ("plug", "ruler", "clip", "stamp", "washer", "rod")
TRAIN_PATTERNS = (
    "A shipment contains {number} {obj} units. Quantity:",
    "The order records {number} copies of {obj}. Count:",
    "The {obj} stock total is {number}. Number:",
    "Inventory entry: {obj}, quantity {number}. Total:",
)
VAL_PATTERNS = (
    "The warehouse received {number} units of {obj}. Count:",
    "For {obj}, the recorded quantity equals {number}. Total:",
)
TEST_PATTERNS = (
    "The package holds {number} items of type {obj}. How many:",
    "A tally of {obj} gives {number} units. Quantity:",
    "Stock record for {obj}: {number} pieces. Count:",
    "Exactly {number} examples of {obj} are present. Number:",
)
FEATURES = (
    "input_mean",
    "early_mean",
    "middle_mean",
    "late_mean",
    "middle_max",
    "middle_min",
    "middle_last",
    "late_last",
    "input_middle_mean",
    "middle_mean_max_min",
)


def examples(objects, patterns):
    return [
        (pattern.format(number=word, obj=obj), label)
        for pattern in patterns
        for obj in objects
        for label, word in enumerate(WORDS)
    ]


def lexical(text):
    matches = re.findall(r"\b(?:" + "|".join(WORDS) + r")\b", text.lower())
    return WORDS.index(matches[0]) if len(matches) == 1 else -1


def extract(model_tuple, rows):
    model, tokenizer, _ = model_tuple
    values = {key: [] for key in FEATURES}
    for prompt, _ in rows:
        ids = tokenizer(prompt, return_tensors="pt", add_special_tokens=False).input_ids
        states = model(ids, output_hidden_states=True, use_cache=False).hidden_states
        first = states[0][0]
        early = states[max(1, len(states) // 4)][0]
        middle = states[len(states) // 2][0]
        late = states[-1][0]
        item = {
            "input_mean": first.mean(0),
            "early_mean": early.mean(0),
            "middle_mean": middle.mean(0),
            "late_mean": late.mean(0),
            "middle_max": middle.amax(0),
            "middle_min": middle.amin(0),
            "middle_last": middle[-1],
            "late_last": late[-1],
            "input_middle_mean": torch.cat((first.mean(0), middle.mean(0))),
            "middle_mean_max_min": torch.cat((middle.mean(0), middle.amax(0), middle.amin(0))),
        }
        for key, vector in item.items():
            values[key].append(vector)
    return {key: torch.stack(rows) for key, rows in values.items()}


def evaluate(model_tuple, train, validation, test):
    train_y, val_y, test_y = [
        torch.tensor([label for _, label in rows]) for rows in (train, validation, test)
    ]
    train_x, val_x, test_x = [extract(model_tuple, rows) for rows in (train, validation, test)]
    candidates = []
    for feature in FEATURES:
        for strength in (0.001, 0.01, 0.1):
            probe = diag.fit(train_x[feature], train_y, len(WORDS), strength)
            score = int(probe(val_x[feature]).argmax(-1).eq(val_y).sum())
            candidates.append((score, feature, strength, probe))
    score, feature, strength, probe = max(candidates, key=lambda row: row[0])
    predictions = probe(test_x[feature]).argmax(-1)
    reference = max(
        (row for row in candidates if row[1] in ("middle_mean", "middle_last", "late_mean", "late_last")),
        key=lambda row: row[0],
    )
    baseline = reference[3](test_x[reference[1]]).argmax(-1)
    lexical_predictions = torch.tensor([lexical(text) for text, _ in test])
    n = len(test)
    correct = int(predictions.eq(test_y).sum())
    per_family = []
    block = len(TEST_OBJECTS) * len(WORDS)
    for index, pattern in enumerate(TEST_PATTERNS):
        start = index * block
        per_family.append(
            {
                "pattern": pattern,
                "cases": block,
                "correct": int(predictions[start : start + block].eq(test_y[start : start + block]).sum()),
            }
        )
    return {
        "architecture": model_tuple[0].config.model_type,
        "train_cases": len(train),
        "validation_cases": len(validation),
        "test_cases": n,
        "selected_feature": feature,
        "ridge_strength": strength,
        "validation_correct": score,
        "test_correct": correct,
        "legacy_feature": reference[1],
        "legacy_correct": int(baseline.eq(test_y).sum()),
        "lexical_correct": int(lexical_predictions.eq(test_y).sum()),
        "feature_bytes": test_x[feature].shape[1] * 4,
        "per_template": per_family,
        "aggregate_gate": correct / n >= 0.75,
        "all_template_gates": all(row["correct"] / row["cases"] >= 0.75 for row in per_family),
    }


def main():
    torch.set_num_threads(2)
    torch.manual_seed(20261212)
    objects = TRAIN_OBJECTS + VAL_OBJECTS + TEST_OBJECTS
    patterns = TRAIN_PATTERNS + VAL_PATTERNS + TEST_PATTERNS
    assert len(set(objects)) == len(objects)
    assert len(set(patterns)) == len(patterns)
    train = examples(TRAIN_OBJECTS, TRAIN_PATTERNS)
    validation = examples(VAL_OBJECTS, VAL_PATTERNS)
    test = examples(TEST_OBJECTS, TEST_PATTERNS)
    with torch.inference_mode():
        models = [v1.load(model) for model in v1.MODELS]
        results = [evaluate(model, train, validation, test) for model in models]
    print(
        json.dumps(
            {
                "scope": "explicit spelled-number recognition; not arithmetic, general semantics or end-to-end transfer",
                "selection": "30 feature/penalty combinations; validation-only selection",
                "lexical_control": "exact unique number word; deliberately strong control on this restricted task",
                "production_qualified": False,
                "models": v1.MODELS,
                "results": results,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
