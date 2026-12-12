"""Token-level attribute probes on fresh segmented entity scenes.

Supervised lexical-label token spans are used only to construct training labels.
Inference scans all tokens; no target word lookup or test span annotation.
"""

import importlib.util
import json
import re
from pathlib import Path

import torch
from torch.nn import functional as F

spec = importlib.util.spec_from_file_location(
    "retrieval", Path(__file__).with_name("heterogeneous_lm_entity_retrieval.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing retrieval experiment")
retrieval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retrieval)
v1, diag, WORDS = retrieval.v1, retrieval.diag, retrieval.WORDS

TRAIN = ("clasp", "awl", "dowel pin", "bearing", "cog", "bobbin")
VAL = ("rivet", "sleeve nut", "punch")
TEST = (("anvil", "spindle", "buckle plate"), ("winch", "shim", "burr"))
TRAIN_PATTERNS = (
    "stock of {obj}: {number} pieces, shade {color}",
    "a {color} batch of {obj} with {number} units",
)
VAL_PATTERN = "the {obj} allocation contains {number} items, colored {color}"
TEST_PATTERNS = (
    "record for {obj}: finish {color}, total {number} items",
    "the shipment contains {number} units of {obj} in {color}",
)
LAYERS = ("input", "middle", "late")


def token_features(model_tuple, text):
    model, tokenizer, _ = model_tuple
    encoded = tokenizer(
        text, return_tensors="pt", add_special_tokens=False, return_offsets_mapping=True
    )
    offsets = encoded.pop("offset_mapping")[0].tolist()
    ids = encoded["input_ids"]
    hidden = model(ids, output_hidden_states=True, use_cache=False).hidden_states
    return offsets, {
        "input": hidden[0][0],
        "middle": hidden[len(hidden) // 2][0],
        "late": hidden[-1][0],
    }


def token_labels(text, offsets, task, label):
    matches = list(re.finditer(r"\b" + re.escape(WORDS[task][label]) + r"\b", text.lower()))
    if len(matches) != 1:
        raise ValueError("training label span must be unique")
    start, end = matches[0].span()
    y = torch.tensor([label if a < end and b > start else 8 for a, b in offsets])
    if not y.eq(label).any():
        raise ValueError("training span not aligned")
    return y


def fit_tokens(rows, labels, penalty):
    # Primal ridge, class-balanced: background tokens cannot dominate the loss.
    x = torch.cat(rows)
    y = torch.cat(labels)
    mean = x.mean(0)
    scale = (x - mean).square().mean().sqrt().clamp_min(1e-8)
    z = (x - mean) / scale
    counts = torch.bincount(y, minlength=9).clamp_min(1).float()
    weights = counts[y].rsqrt()
    target = F.one_hot(y, 9).float()
    design = torch.cat((z, torch.ones(len(z), 1)), dim=1)
    weighted = design * weights[:, None]
    gram = weighted.T @ weighted
    regularizer = penalty * gram.diag().mean().clamp_min(1e-8) * torch.eye(gram.shape[0])
    matrix = torch.linalg.solve(gram + regularizer, weighted.T @ (target * weights[:, None]))

    def predict(features):
        normalized = (features - mean) / scale
        design = torch.cat((normalized, torch.ones(len(normalized), 1)), dim=1)
        logits = design @ matrix
        # Score each attribute against background, using all candidate tokens.
        scores = logits[:, :8] - logits[:, 8:]
        return scores.amax(0)

    return predict


def lexical(text):
    found = [
        [i for i, word in enumerate(words) if re.search(r"\b" + re.escape(word) + r"\b", text.lower())]
        for words in WORDS
    ]
    return tuple(items[0] if len(items) == 1 else -1 for items in found)


def evaluate(model, train, validation, families):
    train_features = [token_features(model, text) for text, _ in train]
    val_rows = [row for scene in validation for row in scene]
    val_data = [token_features(model, text)[1] for _, text, _ in val_rows]
    probes = []
    for task in range(2):
        ys = [
            token_labels(text, offsets, task, pair[task])
            for (text, pair), (offsets, _) in zip(train, train_features, strict=True)
        ]
        candidates = []
        for layer in LAYERS:
            xs = [features[layer] for _, features in train_features]
            for penalty in (0.001, 0.01, 0.1):
                predictor = fit_tokens(xs, ys, penalty)
                score = sum(
                    int(predictor(data[layer]).argmax()) == pair[task]
                    for data, (_, _, pair) in zip(val_data, val_rows, strict=True)
                )
                candidates.append((score, layer, penalty, predictor))
        probes.append(max(candidates, key=lambda row: row[0]))

    def report(scenes):
        rows = [row for scene in scenes for row in scene]
        texts = [text for _, text, _ in rows]
        vectors = retrieval.retrieval_vectors(model, [name for name, _, _ in rows] + texts)
        attrs = {}
        for text in dict.fromkeys(texts):
            _, features = token_features(model, text)
            attrs[text] = tuple(int(predict(features[layer]).argmax()) for _, layer, _, predict in probes)
        counts = {
            "routing": 0,
            "joint": 0,
            "oracle_route": 0,
            "wrong_route": 0,
            "lexical": 0,
            "color": 0,
            "count": 0,
        }
        orders = [0, 0, 0]
        all_three = 0
        for scene in scenes:
            for rotation in range(3):
                ordered = scene[rotation:] + scene[:rotation]
                options = [text for _, text, _ in ordered]
                correct = []
                for i, (name, text, gold) in enumerate(ordered):
                    selected = retrieval.rankings(name, options, vectors, "raw")
                    pred = attrs[options[selected]]
                    counts["routing"] += int(selected == i)
                    counts["joint"] += int(pred == gold)
                    counts["oracle_route"] += int(attrs[text] == gold)
                    counts["wrong_route"] += int(attrs[options[(i + 1) % 3]] == gold)
                    counts["color"] += int(pred[0] == gold[0])
                    counts["count"] += int(pred[1] == gold[1])
                    matched = [s for s in options if re.search(r"\b" + re.escape(name) + r"\b", s)]
                    counts["lexical"] += int(len(matched) == 1 and lexical(matched[0]) == gold)
                    correct.append(pred == gold)
                orders[rotation] += sum(correct)
                all_three += int(all(correct))
        n = len(scenes) * 9
        groups = n // 3
        return {
            "cases": n,
            "counts": counts,
            "all_three_correct": all_three,
            "query_groups": groups,
            "order_correct": orders,
            "joint_gate": (
                counts["joint"] / n >= 0.75
                and counts["joint"] > counts["wrong_route"]
                and all_three / groups >= 0.75
                and all(value / groups >= 0.75 for value in orders)
            ),
        }

    return {
        "architecture": model[0].config.model_type,
        "selection": [
            {"validation_correct": score, "layer": layer, "penalty": penalty}
            for score, layer, penalty, _ in probes
        ],
        "families": [report(scenes) for scenes in families],
    }


def main():
    torch.set_num_threads(2)
    names = TRAIN + VAL + TEST[0] + TEST[1]
    assert len(set(names)) == len(names)
    assert not set(names).intersection(retrieval.TRAIN + retrieval.VAL + retrieval.TEST[0] + retrieval.TEST[1])
    train = [
        (retrieval.clause(pattern, name, pair), pair)
        for name in TRAIN
        for pattern in TRAIN_PATTERNS
        for pair in retrieval.pairs(True)
    ]
    validation = retrieval.scenes(VAL, VAL_PATTERN, True, 51)
    families = [
        retrieval.scenes(names, pattern, False, 61 + i)
        for i, (names, pattern) in enumerate(zip(TEST, TEST_PATTERNS, strict=True))
    ]
    assert not {pair for _, pair in train}.intersection(
        pair for family in families for scene in family for _, _, pair in scene
    )
    with torch.inference_mode():
        models = [v1.load(item) for item in v1.MODELS]
        results = [evaluate(model, train, validation, families) for model in models]
    print(
        json.dumps(
            {
                "scope": "supervised token-level explicit attribute recognition after segmented exact-name retrieval",
                "limitations": "training uses lexical span annotations; no free-form, negation or receiver-transfer claim",
                "train_cases": len(train),
                "validation_scenes": len(validation),
                "production_qualified": False,
                "models": v1.MODELS,
                "results": results,
                "all_token_joint_gates": all(f["joint_gate"] for result in results for f in result["families"]),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
