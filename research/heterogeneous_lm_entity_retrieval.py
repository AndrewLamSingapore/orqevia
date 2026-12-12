"""Separate token-level entity retrieval from supervised attribute extraction."""

import importlib.util
import json
import random
import re
from pathlib import Path

import torch
from torch.nn import functional as F

spec = importlib.util.spec_from_file_location(
    "binding", Path(__file__).with_name("heterogeneous_lm_entity_binding.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing entity binding experiment")
binding = importlib.util.module_from_spec(spec)
spec.loader.exec_module(binding)
numeric, diag, v1 = binding.numeric, binding.diag, binding.v1
WORDS = binding.WORDS
TRAIN = ("gouge", "bracket", "flange", "ferrule", "eyelet", "coupler")
VAL = ("shackle", "bushing", "mandrel")
TEST = (("collar", "clevis", "sprocket"), ("ratchet", "crank", "chisel"))
TRAIN_PATTERNS = (
    "stock of {obj}: {number} pieces, color {color}",
    "the {color} {obj} lot has {number} units",
)
VAL_PATTERN = "inventory of {obj} has shade {color} and quantity {number}"
TEST_PATTERNS = (
    "for {obj}, there are {number} items with a {color} finish",
    "a batch of {number} {color} items is registered as {obj}",
)
FEATURES = ("input_mean", "early_mean", "middle_mean", "late_mean", "input_middle_mean")
ROUTES = ("raw", "middle", "late")


def pairs(seen):
    return [(c, n) for c in range(8) for n in range(8) if ((c + n) % 2 == 0) == seen]


def clause(pattern, name, pair):
    return pattern.format(obj=name, color=WORDS[0][pair[0]], number=WORDS[1][pair[1]])


def train_rows():
    return [
        (clause(pattern, name, pair), pair)
        for name in TRAIN
        for pattern in TRAIN_PATTERNS
        for pair in pairs(True)
    ]


def scenes(names, pattern, seen, seed):
    rng = random.Random(seed)
    rows = []
    universe = pairs(seen)
    for anchor in universe:
        values = [anchor]
        while len(values) < 3:
            choices = [
                p for p in universe
                if all(p[0] != used[0] and p[1] != used[1] for used in values)
            ]
            values.append(rng.choice(choices))
        rng.shuffle(values)
        rows.append([(name, clause(pattern, name, pair), pair) for name, pair in zip(names, values, strict=True)])
    return rows


def attr_features(model, texts):
    unique = list(dict.fromkeys(texts))
    extracted = numeric.extract(model, [(text, 0) for text in unique])
    index = {text: i for i, text in enumerate(unique)}
    return {name: matrix[[index[text] for text in texts]] for name, matrix in extracted.items()}


def retrieval_vectors(model_tuple, texts):
    model, tokenizer, _ = model_tuple
    output = {}
    for text in dict.fromkeys(texts):
        ids = tokenizer(" " + text, return_tensors="pt", add_special_tokens=False).input_ids
        hidden = model(ids, output_hidden_states=True, use_cache=False).hidden_states
        output[text] = {
            "raw": F.normalize(model.get_input_embeddings()(ids)[0], dim=-1),
            "middle": F.normalize(hidden[len(hidden) // 2][0], dim=-1),
            "late": F.normalize(hidden[-1][0], dim=-1),
        }
    return output


def rankings(query, candidates, vectors, mode):
    scores = [
        float((vectors[query][mode] @ vectors[text][mode].T).amax(dim=1).mean())
        for text in candidates
    ]
    return max(range(len(scores)), key=scores.__getitem__)


def evaluate(model, train, validation, test_families):
    train_text = [text for text, _ in train]
    train_y = torch.tensor([pair for _, pair in train])
    val_rows = [row for scene in validation for row in scene]
    val_text = [text for _, text, _ in val_rows]
    val_y = torch.tensor([pair for _, _, pair in val_rows])
    train_x, val_x = attr_features(model, train_text), attr_features(model, val_text)
    probes = []
    for task in range(2):
        candidates = []
        for feature in FEATURES:
            for strength in (0.001, 0.01, 0.1):
                predict = diag.fit(train_x[feature], train_y[:, task], 8, strength)
                score = int(predict(val_x[feature]).argmax(-1).eq(val_y[:, task]).sum())
                candidates.append((score, feature, strength, predict))
        probes.append(max(candidates, key=lambda row: row[0]))
    val_vectors = retrieval_vectors(model, [name for name, _, _ in val_rows] + val_text)

    def route_accuracy(mode):
        return sum(
            rankings(name, [text for _, text, _ in scene], val_vectors, mode) == i
            for scene in validation
            for i, (name, _, _) in enumerate(scene)
        )

    mode = max(ROUTES, key=route_accuracy)

    def report(family):
        rows = [row for scene in family for row in scene]
        texts = [text for _, text, _ in rows]
        vectors = retrieval_vectors(model, [name for name, _, _ in rows] + texts)
        data = attr_features(model, texts)
        predicted = torch.stack([predict(data[feature]).argmax(-1) for _, feature, _, predict in probes], dim=1)
        attrs = {text: tuple(pred.tolist()) for text, pred in zip(texts, predicted, strict=True)}
        result = {
            "routing_correct": 0,
            "joint_correct": 0,
            "oracle_route_joint_correct": 0,
            "wrong_route_joint_correct": 0,
            "lexical_joint_correct": 0,
        }
        order_joint = [0, 0, 0]
        all_queries_correct = 0
        for scene in family:
            for rotation in range(3):
                ordered = scene[rotation:] + scene[:rotation]
                options = [text for _, text, _ in ordered]
                scene_correct = []
                for i, (name, gold_text, gold_pair) in enumerate(ordered):
                    selected = rankings(name, options, vectors, mode)
                    result["routing_correct"] += int(selected == i)
                    joint = attrs[options[selected]] == gold_pair
                    result["joint_correct"] += int(joint)
                    scene_correct.append(joint)
                    result["oracle_route_joint_correct"] += int(attrs[gold_text] == gold_pair)
                    result["wrong_route_joint_correct"] += int(attrs[options[(i + 1) % 3]] == gold_pair)
                    # Explicit grammar-aware control; no gold labels used for extraction.
                    matches = [text for text in options if re.search(r"\b" + re.escape(name) + r"\b", text)]
                    tokens = matches[0].lower().replace(",", " ").replace(":", " ").split() if len(matches) == 1 else []
                    found = [[j for j, word in enumerate(words) if word in tokens] for words in WORDS]
                    lexical = tuple(values[0] if len(values) == 1 else -1 for values in found)
                    result["lexical_joint_correct"] += int(lexical == gold_pair)
                order_joint[rotation] += sum(scene_correct)
                all_queries_correct += int(all(scene_correct))
        n = len(family) * 9
        return {
            "cases": n,
            **result,
            "order_joint_correct": order_joint,
            "cases_per_order": n // 3,
            "all_three_queries_correct": all_queries_correct,
            "query_groups": n // 3,
            "routing_gate": result["routing_correct"] / n >= 0.75,
            "attribute_gate": result["oracle_route_joint_correct"] / n >= 0.75,
            "joint_gate": (
                result["joint_correct"] / n >= 0.75
                and result["joint_correct"] > result["wrong_route_joint_correct"]
                and all_queries_correct / (n // 3) >= 0.75
                and all(value / (n // 3) >= 0.75 for value in order_joint)
            ),
        }

    return {
        "architecture": model[0].config.model_type,
        "routing_mode": mode,
        "validation_routing_correct": {candidate: route_accuracy(candidate) for candidate in ROUTES},
        "validation_routing_cases": len(val_rows),
        "attribute_selection": [
            {"correct": score, "feature": feature, "penalty": strength}
            for score, feature, strength, _ in probes
        ],
        "families": [report(family) for family in test_families],
    }


def main():
    torch.set_num_threads(2)
    names = TRAIN + VAL + TEST[0] + TEST[1]
    assert len(set(names)) == len(names)
    prior = {name for pair in (*binding.TRAIN, binding.VAL, *binding.TEST) for name in pair}
    assert not set(names).intersection(prior)
    train = train_rows()
    validation = scenes(VAL, VAL_PATTERN, True, 21)
    test = [scenes(names, pattern, False, 41 + i) for i, (names, pattern) in enumerate(zip(TEST, TEST_PATTERNS, strict=True))]
    assert not {p for _, p in train}.intersection(p for family in test for scene in family for _, _, p in scene)
    with torch.inference_mode():
        models = [v1.load(model) for model in v1.MODELS]
        results = [evaluate(model, train, validation, test) for model in models]
    print(
        json.dumps(
            {
                "scope": "segmented candidate retrieval by pretrained token similarity, followed by supervised attribute probes",
                "limitations": "explicit candidate segmentation and query name supplied; not free-form entity resolution or receiver transfer",
                "train_attribute_cases": len(train),
                "validation_scenes": len(validation),
                "production_qualified": False,
                "models": v1.MODELS,
                "results": results,
                "all_joint_gates": all(family["joint_gate"] for result in results for family in result["families"]),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
