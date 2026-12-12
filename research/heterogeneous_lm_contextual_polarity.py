"""Paired actual-versus-rejected attribute tests: contextual, not just lexical recognition."""

import importlib.util
import json
import re
from pathlib import Path

import torch

spec = importlib.util.spec_from_file_location(
    "tokens", Path(__file__).with_name("heterogeneous_lm_token_attributes.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing token attribute experiment")
tokens = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tokens)
v1, WORDS = tokens.v1, tokens.WORDS
TRAIN = ("baffle", "chuck", "collet", "gland")
VAL = ("yoke", "flute")
TEST = (("roller", "brush head"), ("cam", "tappet"))
TRAIN_PATTERNS = (
    "The {obj} is {color}, not {other_color}. It has {number} units, not {other_number}.",
    "Reject {other_color} for {obj}; use {color}. Reject {other_number} units; use {number}.",
)
VAL_PATTERN = "For {obj}, the actual shade is {color} rather than {other_color}; actual count {number} rather than {other_number}."
TEST_PATTERNS = (
    "The {obj} is not {other_color} but {color}. It contains not {other_number} but {number} units.",
    "For {obj}, ignore the proposed shade {other_color} and count {other_number}; the confirmed shade is {color} and confirmed count {number}.",
)


def examples(objects, patterns, seen, offset):
    rows = []
    for pattern in patterns:
        for obj in objects:
            for c in range(8):
                for n in range(8):
                    if ((c + n) % 2 == 0) != seen:
                        continue
                    first = (c, n)
                    other = ((c + offset[0]) % 8, (n + offset[1]) % 8)
                    for gold, rejected in ((first, other), (other, first)):
                        text = pattern.format(
                            obj=obj, color=WORDS[0][gold[0]], number=WORDS[1][gold[1]],
                            other_color=WORDS[0][rejected[0]], other_number=WORDS[1][rejected[1]],
                        )
                        rows.append((text, gold))
    assert len(rows) % 2 == 0
    for i in range(0, len(rows), 2):
        left, right = rows[i:i + 2]
        assert left[1][0] != right[1][0] and left[1][1] != right[1][1]
        assert sorted(re.findall(r"\w+", left[0].lower())) == sorted(re.findall(r"\w+", right[0].lower()))
    return rows


def lexical(text, pattern):
    # Explicit deterministic grammar-aware comparison; does not inspect gold labels.
    regex = re.escape(pattern)
    color = "(?:" + "|".join(map(re.escape, WORDS[0])) + ")"
    number = "(?:" + "|".join(map(re.escape, WORDS[1])) + ")"
    for name, expression in (
        ("obj", r"[A-Za-z ]+?"),
        ("color", "(?P<color>" + color + ")"),
        ("number", "(?P<number>" + number + ")"),
        ("other_color", color),
        ("other_number", number),
    ):
        regex = regex.replace(re.escape("{" + name + "}"), expression)
    match = re.fullmatch(regex, text)
    if match is None:
        return (-1, -1)
    return WORDS[0].index(match["color"]), WORDS[1].index(match["number"])


def evaluate(model, train, validation, families):
    train_data = [tokens.token_features(model, text) for text, _ in train]
    val_data = [tokens.token_features(model, text)[1] for text, _ in validation]
    options = []
    for task in range(2):
        labels = [
            tokens.token_labels(text, offsets, task, pair[task])
            for (text, pair), (offsets, _) in zip(train, train_data, strict=True)
        ]
        candidates = []
        for layer in tokens.LAYERS:
            xs = [features[layer] for _, features in train_data]
            for penalty in (0.001, 0.01, 0.1):
                predict = tokens.fit_tokens(xs, labels, penalty)
                score = sum(
                    int(predict(features[layer]).argmax()) == pair[task]
                    for features, (_, pair) in zip(val_data, validation, strict=True)
                )
                candidates.append((score, layer, penalty, predict))
        options.append(candidates)
    modes = {}
    for mode, layers in (
        ("input_only", ("input",)),
        ("contextual_only", ("middle", "late")),
        ("validation_best", tokens.LAYERS),
    ):
        modes[mode] = [
            max((row for row in candidates if row[1] in layers), key=lambda row: row[0])
            for candidates in options
        ]
    reports = []
    for pattern, rows in families:
        data = [tokens.token_features(model, text)[1] for text, _ in rows]
        y = torch.tensor([pair for _, pair in rows])
        n = len(y)
        methods = {"grammar_control": torch.tensor([lexical(text, pattern) for text, _ in rows])}
        for mode, probes in modes.items():
            methods[mode] = torch.tensor(
                [
                    [int(predict(features[layer]).argmax()) for _, layer, _, predict in probes]
                    for features in data
                ]
            )
        results = {}
        for name, predicted in methods.items():
            correct = predicted.eq(y)
            joint = correct.all(-1)
            paired = int(joint.reshape(-1, 2).all(-1).sum())
            results[name] = {
                "color": int(correct[:, 0].sum()),
                "count": int(correct[:, 1].sum()),
                "joint": int(joint.sum()),
                "both_contrasts": paired,
                "joint_and_pair_gate": int(joint.sum()) / n >= 0.75 and paired / (n // 2) >= 0.75,
            }
        reports.append(
            {
                "pattern": pattern,
                "cases": n,
                "contrast_pairs": n // 2,
                "results": results,
                "context_beats_input": (
                    results["contextual_only"]["both_contrasts"] > results["input_only"]["both_contrasts"]
                ),
            }
        )
    return {
        "architecture": model[0].config.model_type,
        "selection": {
            name: [
                {"validation_correct": score, "layer": layer, "penalty": penalty}
                for score, layer, penalty, _ in probes
            ]
            for name, probes in modes.items()
        },
        "families": reports,
    }


def main():
    torch.set_num_threads(2)
    names = TRAIN + VAL + TEST[0] + TEST[1]
    assert len(names) == len(set(names))
    prior = tokens.TRAIN + tokens.VAL + tokens.TEST[0] + tokens.TEST[1]
    assert not set(names).intersection(prior)
    train = examples(TRAIN, TRAIN_PATTERNS, True, (2, 4))
    validation = examples(VAL, (VAL_PATTERN,), True, (4, 2))
    families = [
        (pattern, examples(objects, (pattern,), False, offset))
        for objects, pattern, offset in zip(TEST, TEST_PATTERNS, ((6, 2), (2, 6)), strict=True)
    ]
    assert not {pair for _, pair in train}.intersection(pair for _, rows in families for _, pair in rows)
    with torch.inference_mode():
        models = [v1.load(item) for item in v1.MODELS]
        results = [evaluate(model, train, validation, families) for model in models]
    print(
        json.dumps(
            {
                "scope": "explicit actual-versus-rejected color/count recognition in paired templates",
                "limitations": "authored grammar, training lexical spans, no arbitrary reasoning or receiver transfer",
                "train_cases": len(train),
                "validation_cases": len(validation),
                "production_qualified": False,
                "models": v1.MODELS,
                "results": results,
                "all_context_gates": all(
                    row["results"]["contextual_only"]["joint_and_pair_gate"] and row["context_beats_input"]
                    for result in results for row in result["families"]
                ),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
