"""Research-only nonlinear input bridge with independent color/count fixtures."""

import importlib.util
import json
import math
from pathlib import Path

import torch
from torch import nn

spec = importlib.util.spec_from_file_location("bridge_v1", Path(__file__).with_name("heterogeneous_lm_bridge.py"))
if spec is None or spec.loader is None:
    raise RuntimeError("missing frozen model loader")
v1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v1)

TRAIN = v1.TRAIN_OBJECTS
TEST = ("spoon", "kite", "wallet", "drum", "basket", "candle")
TASKS = (
    (
        "color",
        v1.COLORS,
        v1.TRAIN_TEMPLATES,
        ("A {obj} was dyed {color}. Its hue is", "The {obj} appears {color}. Its shade is"),
        "The object is",
        ". Its color is",
    ),
    (
        "count",
        ("one", "two", "three", "four", "five", "six", "seven", "eight"),
        ("There are {color} examples of {obj}. The quantity is", "A pile contains {color} units of {obj}. Count:"),
        ("I counted {color} units of {obj}. The total is", "Exactly {color} copies of {obj} exist. Quantity:"),
        "The quantity is",
        ". The count is",
    ),
)


def candidate_ids(tokenizer, words):
    tokens = [tokenizer.encode(" " + word, add_special_tokens=False) for word in words]
    if any(len(item) != 1 for item in tokens) or len({tuple(item) for item in tokens}) != len(words):
        raise ValueError("candidate tokenization incompatible")
    return torch.tensor([item[0] for item in tokens])


def fixtures(objects, templates, words):
    return [
        (template.format(obj=obj, color=word), label)
        for template in templates
        for obj in objects
        for label, word in enumerate(words)
    ]


def fit(train_x, targets):
    mx, my = train_x.mean(0), targets.mean(0)
    x, y = train_x - mx, targets - my
    gram = x @ x.T
    penalty = (0.01 * gram.diag().mean()).clamp_min(1e-8)
    ridge = x.T @ torch.linalg.solve(gram + penalty * torch.eye(len(x)), y)
    sx = x.square().mean().sqrt().clamp_min(1e-8)
    sy = y.square().mean().sqrt().clamp_min(1e-8)
    network = nn.Sequential(nn.Linear(x.shape[1], 128), nn.Tanh(), nn.Linear(128, y.shape[1]))
    optimizer = torch.optim.AdamW(network.parameters(), lr=0.003, weight_decay=0.01)
    for _ in range(200):
        optimizer.zero_grad()
        loss = (network(x / sx) - y / sy).square().mean()
        loss.backward()
        optimizer.step()
    network.eval()

    def linear(rows):
        return (rows - mx) @ ridge + my

    def nonlinear(rows):
        return network((rows - mx) / sx) * sy + my

    return linear, nonlinear, my, sum(p.numel() for p in network.parameters())


def int8_roundtrip(rows):
    # One float32 scale and one signed byte per component, per message.
    scale = (rows.abs().amax(dim=1, keepdim=True) / 127).clamp_min(1e-8)
    quantized = (rows / scale).round().clamp(-127, 127).to(torch.int8)
    return quantized.float() * scale, rows.shape[1] + 4


def paired_pvalue(candidate, baseline):
    wins = int((candidate & ~baseline).sum())
    losses = int((baseline & ~candidate).sum())
    n = wins + losses
    return min(1.0, 2 * sum(math.comb(n, k) / 2**n for k in range(min(wins, losses) + 1)))


def evaluate(sender, receiver, task, train_x, test_x, train_labels, labels, test):
    name, words, _, _, prefix_text, suffix_text = task
    model, tokenizer, _ = receiver
    ids = candidate_ids(tokenizer, words)
    embedding = model.get_input_embeddings()
    with torch.no_grad():
        targets = embedding(ids[train_labels])
        prefix = embedding(torch.tensor(tokenizer.encode(prefix_text, add_special_tokens=False))).unsqueeze(0)
        suffix = embedding(torch.tensor(tokenizer.encode(suffix_text, add_special_tokens=False))).unsqueeze(0)
    torch.manual_seed(20261211)
    linear, nonlinear, mean, params = fit(train_x, targets)

    @torch.no_grad()
    def predict(soft):
        chunks = []
        for batch in soft.split(16):
            if not torch.isfinite(batch).all():
                raise ValueError("nonfinite projected input")
            n = len(batch)
            inputs = torch.cat((prefix.expand(n, -1, -1), batch.unsqueeze(1), suffix.expand(n, -1, -1)), dim=1)
            logits = model(inputs_embeds=inputs, use_cache=False).logits[:, -1, ids]
            if not torch.isfinite(logits).all():
                raise ValueError("nonfinite receiver scores")
            chunks.append(logits.argmax(-1))
        return torch.cat(chunks)

    with torch.no_grad():
        restored, compressed_bytes = int8_roundtrip(test_x)
        mapped = nonlinear(test_x)
        shuffled = test_x.reshape(-1, len(words), test_x.shape[-1]).roll(1, 1).reshape_as(test_x)
        full = model.get_output_embeddings()(v1.states(model, tokenizer, test))[:, ids].argmax(-1)
        neutral = tokenizer(prefix_text + " unknown" + suffix_text, return_tensors="pt").input_ids
        no_message = model(neutral, use_cache=False).logits[:, -1, ids].argmax(-1).expand(len(labels))
        predictions = {
            "linear": predict(linear(test_x)),
            "nonlinear": predict(mapped),
            "nonlinear_int8": predict(nonlinear(restored)),
            "shuffled": predict(nonlinear(shuffled)),
            "mean": predict(mean.expand_as(mapped)),
            "no_message": no_message,
            "minimal_text": predict(embedding(ids[labels])),
            "original_text": full,
        }
    correct = {key: values.eq(labels) for key, values in predictions.items()}
    scores = {key: int(values.sum()) for key, values in correct.items()}
    p = paired_pvalue(correct["nonlinear"], correct["linear"])
    n = len(labels)
    return {
        "task": name,
        "sender": sender[0].config.model_type,
        "receiver": model.config.model_type,
        "cases": n,
        "correct": scores,
        "paired_two_sided_p": p,
        "projector_parameters": params,
        "fp32_latent_bytes": test_x.shape[1] * 4,
        "int8_latent_bytes_with_scale": compressed_bytes,
        "minimal_text_bytes_total": sum(len((" " + words[label]).encode()) for _, label in test),
        "original_text_bytes_total": sum(len(prompt.encode()) for prompt, _ in test),
        "nonlinear_gate": (
            scores["nonlinear"] / n >= 0.75
            and scores["nonlinear"] > max(scores[key] for key in ("linear", "shuffled", "mean", "no_message"))
            and p < 0.0125
        ),
        "compression_gate": scores["nonlinear_int8"] >= scores["nonlinear"] - math.floor(0.02 * n),
    }


def main():
    torch.set_num_threads(2)
    torch.manual_seed(20261211)
    assert not set(TEST) & (set(TRAIN) | set(v1.TEST_OBJECTS) | {"vase", "scarf", "umbrella", "bench"})
    models = [v1.load(model) for model in v1.MODELS]
    results = []
    for task in TASKS:
        _, words, train_templates, test_templates, _, _ = task
        assert not set(train_templates) & set(test_templates)
        train = fixtures(TRAIN, train_templates, words)
        test = fixtures(TEST, test_templates, words)
        assert not {p for p, _ in train} & {p for p, _ in test}
        train_labels = torch.tensor([label for _, label in train])
        labels = torch.tensor([label for _, label in test])
        with torch.no_grad():
            training = [v1.states(m, t, train) for m, t, _ in models]
            testing = [v1.states(m, t, test) for m, t, _ in models]
        for a, b in ((0, 1), (1, 0)):
            results.append(evaluate(models[a], models[b], task, training[a], testing[a], train_labels, labels, test))
    print(
        json.dumps(
            {
                "scope": "separately supervised color and count tasks; not unseen-task generalization",
                "test_design": "new objects and templates; authored fixtures, not externally blind",
                "compression_scope": "simulated int8 roundtrip, not authenticated transport",
                "models": v1.MODELS,
                "production_qualified": False,
                "all_nonlinear_gates": all(r["nonlinear_gate"] for r in results),
                "results": results,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
