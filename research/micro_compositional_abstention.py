"""Synthetic clause-role composition, selective prediction, and deterministic baseline."""

import itertools
import json
import random
import re
import statistics
import time

import torch
from torch import nn

POSITIVE = ("approved", "accepted", "confirmed", "selected")
NEGATIVE = ("rejected", "excluded", "discarded", "denied")
NEUTRAL = ("mentioned", "recorded", "listed", "noted")
COLORS = ("red", "blue", "green", "yellow", "black", "white", "purple", "orange")
COUNTS = ("one", "two", "three", "four", "five", "six", "seven", "eight")
SEEDS = (17, 31, 53)
# Each construction contains exactly one explicit candidate. Wrappers and
# cue/negation combinations are split independently of candidate identity.
WRAPPERS = (
    "{label} is {cue}",
    "the entry {label} was {cue}",
    "status for {label} is {cue}",
    "{cue} is the status of {label}",
    "the status is {cue} for {label}",
    "for the entry {label} the status was {cue}",
)
MODIFIERS = ("", "currently ", "explicitly ", "formally ")


def role(cue, negated):
    if cue in NEUTRAL:
        return 2
    return int((cue in NEGATIVE) != negated)


def fixture(split):
    rows = []
    for i, cue in enumerate(POSITIVE + NEGATIVE + NEUTRAL):
        for negated, wrapper, modifier in itertools.product(range(2), range(6), range(4)):
            bucket = (i + 2 * negated + wrapper + modifier) % 5
            target = "train" if bucket < 3 else "validation" if bucket == 3 else "test"
            if target != split:
                continue
            label = (COLORS + COUNTS)[(i + wrapper + modifier) % 16]
            phrase = MODIFIERS[modifier] + ("not " if negated else "") + cue
            text = WRAPPERS[wrapper].format(label=label, cue=phrase)
            rows.append((text, role(cue, negated)))
    return rows


def tokens(text):
    return ["@candidate" if word in COLORS + COUNTS else word for word in re.findall(r"[a-z]+", text.lower())]


def encode(text, vocab):
    vector = torch.zeros(len(vocab) + 1)
    for word in tokens(text):
        vector[vocab.get(word, len(vocab))] += 1
    return vector


def rule(text):
    words = tokens(text)
    recognized = [word for word in words if word in POSITIVE + NEGATIVE + NEUTRAL]
    if len(recognized) != 1 or words.count("@candidate") != 1 or words.count("not") > 1:
        return 2
    return role(recognized[0], "not" in words)


def scenes(rows, seed):
    rng = random.Random(seed)
    pools = [[text for text, label in rows if label == role_id] for role_id in range(3)]
    results = []
    for kind, roles in (
        ("valid", (0, 1)),
        ("conflicting_accepted", (0, 0)),
        ("conflicting_rejected", (1, 1)),
        ("unknown", (0, 2)),
    ):
        for _ in range(128):
            clauses = [rng.choice(pools[r]) for r in roles]
            if rng.randrange(2):
                clauses.reverse()
                expected = 1 if kind == "valid" else -1
            else:
                expected = 0 if kind == "valid" else -1
            results.append((kind, clauses, expected))
    return results


def choose(roles):
    return roles.index(0) if sorted(roles) == [0, 1] else -1


def evaluate(scenes_data, predict):
    results = {}
    for kind, clauses, gold in scenes_data:
        row = results.setdefault(kind, {"cases": 0, "correct": 0, "answered": 0, "wrong_answered": 0})
        decision = choose([predict(clause) for clause in clauses])
        row["cases"] += 1
        row["correct"] += int(decision == gold)
        row["answered"] += int(decision != -1)
        row["wrong_answered"] += int(decision != -1 and decision != gold)
    return results


def gate(results):
    valid = results["valid"]
    return (
        valid["correct"] / valid["cases"] >= 0.90
        and valid["wrong_answered"] == 0
        and all(r["answered"] == 0 for k, r in results.items() if k != "valid")
    )


def train_one(hidden, seed, vocab, train_rows, validation_rows, test_scenes, export=None):
    torch.manual_seed(seed)
    inputs = len(vocab) + 1
    model = (
        nn.Linear(inputs, 3)
        if hidden == 0
        else nn.Sequential(nn.Linear(inputs, hidden), nn.Tanh(), nn.Linear(hidden, 3))
    )
    x = torch.stack([encode(text, vocab) for text, _ in train_rows])
    y = torch.tensor([label for _, label in train_rows])
    vx = torch.stack([encode(text, vocab) for text, _ in validation_rows])
    vy = torch.tensor([label for _, label in validation_rows])
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.03)
    start = time.perf_counter()
    for _ in range(250):
        optimizer.zero_grad()
        loss = nn.functional.cross_entropy(model(x), y)
        loss.backward()
        optimizer.step()
    training_ms = (time.perf_counter() - start) * 1000
    model.eval()
    with torch.inference_mode():
        validation_probs = model(vx).softmax(-1)
        thresholds = (0.5, 0.7, 0.85, 0.95)
        # Choose coverage only among thresholds with zero validation false accepts.
        candidates = []
        validation_scenes = scenes(validation_rows, 601)
        for threshold in thresholds:

            def predict(text, cutoff=threshold):
                probs = model(encode(text, vocab)).softmax(-1)
                score, label = probs.max(0)
                return int(label) if float(score) >= cutoff else 2

            result = evaluate(validation_scenes, predict)
            safe = all(row["wrong_answered"] == 0 for row in result.values())
            candidates.append((safe, result["valid"]["correct"], threshold))
        safe_options = [r for r in candidates if r[0]]
        threshold = max(safe_options, key=lambda r: (r[1], r[2]))[2] if safe_options else 1.1

        def selected(text):
            probs = model(encode(text, vocab)).softmax(-1)
            score, label = probs.max(0)
            return int(label) if float(score) >= threshold else 2

        results = evaluate(test_scenes, selected)
        # Warm CPU scene latency includes explicit token encoding, role selection and decision.
        sample = [clauses for _, clauses, _ in test_scenes]
        timings = []
        for _ in range(3):
            start = time.perf_counter()
            for clauses in sample:
                choose([selected(clause) for clause in clauses])
            timings.append((time.perf_counter() - start) * 1000 / len(sample))
    if export is not None:
        export(model, threshold)
    count = sum(p.numel() for p in model.parameters())
    return {
        "seed": seed,
        "hidden": hidden,
        "parameters": count,
        "fp32_parameter_bytes": count * 4,
        "training_ms": training_ms,
        "validation_clause_correct": int(validation_probs.argmax(-1).eq(vy).sum()),
        "threshold": threshold,
        "test": results,
        "median_scene_ms": statistics.median(timings),
        "qualified": gate(results),
    }


def main():
    torch.set_num_threads(2)
    train, validation, test = (fixture(split) for split in ("train", "validation", "test"))
    signatures = [{tuple(tokens(text)) for text, _ in rows} for rows in (train, validation, test)]
    assert not signatures[0].intersection(signatures[1] | signatures[2])
    assert not signatures[1].intersection(signatures[2])
    bag_signatures = [{tuple(sorted(tokens(text))) for text, _ in rows} for rows in (train, validation, test)]
    vocab = {token: i for i, token in enumerate(sorted({word for text, _ in train for word in tokens(text)}))}
    # Explicitly report novel masked structures and repeated scenes.
    test_scenes = scenes(test, 901)
    baseline = evaluate(test_scenes, rule)
    assert gate(baseline)
    timings = []
    for _ in range(3):
        start = time.perf_counter()
        for _, clauses, _ in test_scenes:
            choose([rule(clause) for clause in clauses])
        timings.append((time.perf_counter() - start) * 1000 / len(test_scenes))
    models = [train_one(hidden, seed, vocab, train, validation, test_scenes) for hidden in (0, 4, 16) for seed in SEEDS]
    qualified = []
    for hidden in (0, 4, 16):
        group = [r for r in models if r["hidden"] == hidden]
        if all(r["qualified"] for r in group):
            qualified.append(group[0]["parameters"])
    print(
        json.dumps(
            {
                "scope": "synthetic explicit clause cues, known vocabulary, held-out cue/wrapper combinations",
                "production_qualified": False,
                "unique_masked_clauses": [len(s) for s in signatures],
                "unique_bag_features": [len(s) for s in bag_signatures],
                "test_bags_seen_in_train": len(bag_signatures[2].intersection(bag_signatures[0])),
                "scene_cases_per_model": len(test_scenes),
                "unique_ordered_test_scenes": len({tuple(clauses) for _, clauses, _ in test_scenes}),
                "deterministic": baseline,
                "deterministic_median_scene_ms": statistics.median(timings),
                "models": models,
                "smallest_all_seed_qualified_parameters": min(qualified) if qualified else None,
                "limitations": "explicit segmented clauses and known cue lexicon; authored synthetic test, not independent blind evaluation",
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
