"""Train tiny contextual selectors without pretrained weights; synthetic research only."""

import itertools
import json
import re
import statistics
import time

import torch
from torch import nn

COLORS = ("red", "blue", "green", "yellow", "black", "white", "purple", "orange")
COUNTS = ("one", "two", "three", "four", "five", "six", "seven", "eight")
TRAIN = (
    "The {obj} is {color}, not {other_color}. It has {number} units, not {other_number}.",
    "Reject {other_color} for {obj}; use {color}. Reject {other_number} units; use {number}.",
    "For {obj} use {color} instead of {other_color}; reject {other_number} and accept {number} units.",
    "Do not use {other_color} for {obj}; use {color}. Accept {number} units rather than {other_number}.",
    "The confirmed shade is {color}; reject {other_color}. The proposed count {other_number} is rejected; use {number}.",
    "The proposed shade {other_color} is rejected; use {color}. The confirmed count is {number}; reject {other_number}.",
    "Use {color} for {obj}; ignore {other_color}. Ignore {other_number} units; use {number}.",
    "Ignore {other_color}; the actual shade is {color}. Use {number} units, not {other_number}.",
)
VALIDATION = (
    "For {obj}, the actual shade is {color} rather than {other_color}; actual count {number} rather than {other_number}.",
    "Reject the proposed {other_color} and use {color} for {obj}; accept {number} units instead of {other_number}.",
)
TEST = (
    "The {obj} is not {other_color} but {color}. It contains not {other_number} but {number} units.",
    "For {obj}, ignore the proposed shade {other_color} and count {other_number}; the confirmed shade is {color} and confirmed count {number}.",
    "The {obj} should be {color}, rather than {other_color}; the estimate of {other_number} units is wrong, use {number}.",
    "For {obj}, the rejected shade is {other_color}; the accepted shade is {color}. The accepted count is {number}, not {other_number}.",
)
SEEDS = (17, 31, 53)
CONFIGS = ((8, 8), (16, 32), (32, 96))


def examples(pattern, objects, parity):
    rows = []
    for obj, c, n in itertools.product(objects, range(8), range(8)):
        if (c + n) % 2 != parity:
            continue
        other = ((c + 2) % 8, (n + 4) % 8)
        for gold, wrong in (((c, n), other), (other, (c, n))):
            text = pattern.format(
                obj=obj,
                color=COLORS[gold[0]],
                other_color=COLORS[wrong[0]],
                number=COUNTS[gold[1]],
                other_number=COUNTS[wrong[1]],
            )
            rows.append((text, gold))
    return rows


def parse(text):
    words = re.findall(r"[a-z]+|[^\w\s]", text.lower())
    candidates = [[], []]
    masked = []
    for word in words:
        if word in COLORS:
            candidates[0].append(COLORS.index(word))
            masked.append("@color")
        elif word in COUNTS:
            candidates[1].append(COUNTS.index(word))
            masked.append("@count")
        else:
            masked.append(word)
    if any(len(values) != 2 or len(set(values)) != 2 for values in candidates):
        raise ValueError("ambiguous explicit labels")
    return masked, candidates


def prepare(rows, vocab):
    parsed = [parse(text) for text, _ in rows]
    width = max(len(words) for words, _ in parsed)
    xs = torch.zeros((len(rows), width), dtype=torch.long)
    ys = []
    for i, ((words, candidates), (_, gold)) in enumerate(zip(parsed, rows, strict=True)):
        xs[i, :len(words)] = torch.tensor([vocab.get(word, 1) for word in words])
        ys.append([values.index(value) for values, value in zip(candidates, gold, strict=True)])
    return xs, torch.tensor(ys)


class Selector(nn.Module):
    def __init__(self, vocab_size, embedding, hidden):
        super().__init__()
        self.embedding = nn.Embedding(vocab_size, embedding, padding_idx=0)
        self.rnn = nn.GRU(embedding, hidden, batch_first=True, bidirectional=True)
        self.output = nn.Linear(hidden * 2, 4)

    def forward(self, ids):
        features, _ = self.rnn(self.embedding(ids))
        mask = ids.ne(0).unsqueeze(-1)
        pooled = (features * mask).sum(1) / mask.sum(1).clamp_min(1)
        return self.output(pooled).reshape(-1, 2, 2)


def metrics(pred, gold):
    correct = pred.eq(gold)
    joint = correct.all(1)
    return {
        "cases": len(gold),
        "joint": int(joint.sum()),
        "both_contrasts": int(joint.reshape(-1, 2).all(1).sum()),
    }


def run(config, seed, vocab, train, validation, test):
    torch.manual_seed(seed)
    model = Selector(len(vocab) + 2, *config)
    parameters = sum(p.numel() for p in model.parameters())
    assert parameters < 1_000_000
    optimizer = torch.optim.AdamW(model.parameters(), lr=0.01)
    x, y = train
    vx, vy = validation
    best_score = -1
    started = time.perf_counter()
    for epoch in range(40):
        model.train()
        for batch in torch.randperm(len(x)).split(128):
            optimizer.zero_grad()
            loss = nn.functional.cross_entropy(model(x[batch]).reshape(-1, 2), y[batch].reshape(-1))
            loss.backward()
            optimizer.step()
        model.eval()
        with torch.no_grad():
            score = int(model(vx).argmax(-1).eq(vy).all(1).sum())
        if score > best_score:
            best_score = score
            best = {k: v.detach().clone() for k, v in model.state_dict().items()}
            best_epoch = epoch + 1
    training_ms = (time.perf_counter() - started) * 1000
    model.load_state_dict(best)
    model.eval()
    reports = []
    with torch.inference_mode():
        for tx, ty in test:
            pred = model(tx).argmax(-1)
            report = metrics(pred, ty)
            controls = [metrics(torch.tensor(pair).expand_as(ty), ty) for pair in itertools.product(range(2), repeat=2)]
            report["fixed_position_controls"] = controls
            # Batch-one CPU forward only; preprocessing and model load excluded.
            model(tx[:1])
            elapsed = []
            for _ in range(3):
                start = time.perf_counter()
                for row in tx:
                    model(row.unsqueeze(0))
                elapsed.append((time.perf_counter() - start) * 1000 / len(tx))
            report["median_forward_ms"] = statistics.median(elapsed)
            report["joint_pair_gate"] = (
                report["joint"] / len(ty) >= 0.75
                and report["both_contrasts"] / (len(ty) // 2) >= 0.75
            )
            reports.append(report)
    aggregate_pairs = sum(r["both_contrasts"] for r in reports)
    strongest_position = max(sum(r["fixed_position_controls"][i]["both_contrasts"] for r in reports) for i in range(4))
    return {
        "embedding": config[0],
        "hidden": config[1],
        "seed": seed,
        "parameters": parameters,
        "fp32_parameter_bytes": parameters * 4,
        "training_ms": training_ms,
        "validation_joint": best_score,
        "selected_epoch": best_epoch,
        "families": reports,
        "beats_fixed_position": aggregate_pairs > strongest_position,
        "qualified": all(r["joint_pair_gate"] for r in reports) and aggregate_pairs > strongest_position,
    }


def main():
    torch.set_num_threads(2)
    train_rows = [row for pattern in TRAIN for row in examples(pattern, ("baffle", "collet"), 0)]
    val_rows = [row for pattern in VALIDATION for row in examples(pattern, ("yoke",), 0)]
    test_rows = [examples(pattern, ("roller", "stator"), 1) for pattern in TEST]
    train_pairs = {gold for _, gold in train_rows}
    assert not train_pairs.intersection(gold for rows in test_rows for _, gold in rows)
    assert not {text for text, _ in train_rows}.intersection(text for rows in test_rows for text, _ in rows)
    vocab = {
        token: i + 2
        for i, token in enumerate(sorted({token for text, _ in train_rows for token in parse(text)[0]}))
    }
    train = prepare(train_rows, vocab)
    validation = prepare(val_rows, vocab)
    test = [prepare(rows, vocab) for rows in test_rows]
    reports = [run(config, seed, vocab, train, validation, test) for config in CONFIGS for seed in SEEDS]
    qualified = [
        min(r["parameters"] for r in reports if (r["embedding"], r["hidden"]) == config)
        for config in CONFIGS
        if all(r["qualified"] for r in reports if (r["embedding"], r["hidden"]) == config)
    ]
    print(
        json.dumps(
            {
                "scope": "task-specific trained position selector on explicit lexical candidates; no pretrained model",
                "limitations": "authored templates, known label vocabulary, masked contrast pairs share identical features, not independent blind reasoning",
                "production_qualified": False,
                "train_cases": len(train_rows),
                "validation_cases": len(val_rows),
                "test_cases_per_seed": sum(map(len, test_rows)),
                "seeds": SEEDS,
                "reports": reports,
                "smallest_all_seed_qualified_parameters": min(qualified) if qualified else None,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
