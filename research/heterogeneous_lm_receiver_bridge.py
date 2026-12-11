"""Receiver-loss and quantization-aware bridge; exploratory, not production."""

import copy
import importlib.util
import json
import math
import struct
from pathlib import Path

import torch
from torch import nn

spec = importlib.util.spec_from_file_location(
    "bridge_v3", Path(__file__).with_name("heterogeneous_lm_nonlinear_bridge.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing previous bridge")
v3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v3)
v1 = v3.v1

VALIDATION = ("broom", "suitcase", "tray", "jug")
TEST = ("stool", "napkin", "glove", "bin", "rug", "mug")
VALIDATION_TEMPLATES = (
    ("The {obj} is painted {color}. Its hue is",),
    ("The stock contains {color} units of {obj}. Total:",),
)
TEST_TEMPLATES = (
    ("Observe the {obj}, colored {color}. Shade:", "A {color} {obj} is shown. Its color is"),
    ("Inventory: {color} copies of {obj}. Number:", "There are exactly {color} units of {obj}. Total:"),
)


def wire_roundtrip(rows):
    restored = []
    widths = set()
    for row in rows:
        scale = max(float(row.abs().max()) / 127, 1e-8)
        codes = (row / scale).round().clamp(-127, 127).to(torch.int8).tolist()
        packet = struct.pack(f"<f{len(codes)}b", scale, *codes)
        received_scale, *received_codes = struct.unpack(f"<f{len(codes)}b", packet)
        restored.append(torch.tensor(received_codes, dtype=row.dtype) * received_scale)
        widths.add(len(packet))
    assert len(widths) == 1
    return torch.stack(restored), widths.pop()


def ridge_fit(x, y):
    mx, my = x.mean(0), y.mean(0)
    x = x - mx
    gram = x @ x.T
    penalty = (0.01 * gram.diag().mean()).clamp_min(1e-8)
    weight = x.T @ torch.linalg.solve(gram + penalty * torch.eye(len(x)), y - my)

    def project(rows):
        return (rows - mx) @ weight + my

    return project


def evaluate(sender, receiver, task, training, validation, testing):
    name, words, _, _, prefix_text, suffix_text = task
    model, tokenizer, _ = receiver
    ids = v3.candidate_ids(tokenizer, words)
    train_x, train_y, _ = training
    val_x, val_y, _ = validation
    test_x, test_y, examples = testing
    model.eval()
    model.requires_grad_(False)
    embedding = model.get_input_embeddings()
    with torch.no_grad():
        targets = embedding(ids[train_y])
        prefix = embedding(torch.tensor(tokenizer.encode(prefix_text, add_special_tokens=False))).unsqueeze(0)
        suffix = embedding(torch.tensor(tokenizer.encode(suffix_text, add_special_tokens=False))).unsqueeze(0)
        mean = train_x.mean(0)
        scale = (train_x - mean).square().mean().sqrt().clamp_min(1e-8)
        target_scale = targets.square().mean().sqrt().clamp_min(1e-8)
        ridge = ridge_fit(train_x, targets)
        sender_probe = ridge_fit(train_x, nn.functional.one_hot(train_y, len(words)).float())
        train_int8, _ = wire_roundtrip(train_x)
        val_int8, _ = wire_roundtrip(val_x)

    def logits(soft):
        n = len(soft)
        inputs = torch.cat((prefix.expand(n, -1, -1), soft.unsqueeze(1), suffix.expand(n, -1, -1)), dim=1)
        values = model(inputs_embeds=inputs, use_cache=False).logits[:, -1, ids]
        if not torch.isfinite(values).all():
            raise ValueError("nonfinite receiver scores")
        return values

    torch.manual_seed(20261212)
    residual = nn.Sequential(nn.Linear(train_x.shape[1], 128), nn.Tanh(), nn.Linear(128, targets.shape[1]))
    nn.init.zeros_(residual[-1].weight)
    nn.init.zeros_(residual[-1].bias)
    optimizer = torch.optim.AdamW(residual.parameters(), lr=0.001, weight_decay=0.01)

    def project(rows):
        return ridge(rows) + residual((rows - mean) / scale) * target_scale

    @torch.no_grad()
    def predict(soft):
        return torch.cat([logits(chunk).argmax(-1) for chunk in soft.split(16)])

    @torch.no_grad()
    def validation_score():
        return min(
            int(predict(project(val_x)).eq(val_y).sum()),
            int(predict(project(val_int8)).eq(val_y).sum()),
        )

    best = copy.deepcopy(residual.state_dict())
    best_score = validation_score()
    selected_step = 0
    for step in range(1, 81):
        idx = torch.randperm(len(train_y))[:8]
        optimizer.zero_grad()
        raw = project(train_x[idx])
        quantized = project(train_int8[idx])
        loss = (
            nn.functional.cross_entropy(logits(raw), train_y[idx])
            + nn.functional.cross_entropy(logits(quantized), train_y[idx])
        ) / 2
        loss = loss + 0.01 * ((raw - targets[idx]) / target_scale).square().mean()
        loss.backward()
        nn.utils.clip_grad_norm_(residual.parameters(), 1.0, error_if_nonfinite=True)
        optimizer.step()
        if step in (20, 40, 60, 80):
            score = validation_score()
            if score > best_score:
                best, best_score, selected_step = copy.deepcopy(residual.state_dict()), score, step
    residual.load_state_dict(best)
    residual.eval()

    with torch.no_grad():
        test_int8, wire_bytes = wire_roundtrip(test_x)
        shuffled = test_x.reshape(-1, len(words), test_x.shape[-1]).roll(1, 1).reshape_as(test_x)
        neutral = tokenizer(prefix_text + " unknown" + suffix_text, return_tensors="pt").input_ids
        no_message = model(neutral, use_cache=False).logits[:, -1, ids].argmax(-1).expand(len(test_y))
        original = model.get_output_embeddings()(v1.states(model, tokenizer, examples))[:, ids].argmax(-1)
        predictions = {
            "ridge": predict(ridge(test_x)),
            "ridge_int8": predict(ridge(test_int8)),
            "receiver_aware": predict(project(test_x)),
            "receiver_aware_int8": predict(project(test_int8)),
            "shuffled": predict(project(shuffled)),
            "mean": predict(project(mean.expand_as(test_x))),
            "no_message": no_message,
            "sender_only_probe": sender_probe(test_x).argmax(-1),
            "minimal_text": predict(embedding(ids[test_y])),
            "original_text": original,
        }
    correct = {key: value.eq(test_y) for key, value in predictions.items()}
    scores = {key: int(value.sum()) for key, value in correct.items()}
    n = len(test_y)
    p = v3.paired_pvalue(correct["receiver_aware"], correct["ridge"])
    full = scores["receiver_aware"]
    compressed = scores["receiver_aware_int8"]
    return {
        "task": name,
        "sender": sender[0].config.model_type,
        "receiver": model.config.model_type,
        "cases": n,
        "validation_cases": len(val_y),
        "selected_step": selected_step,
        "validation_worst_mode_correct": best_score,
        "correct": scores,
        "paired_two_sided_p": p,
        "fp32_bytes": test_x.shape[1] * 4,
        "int8_bytes": wire_bytes,
        "minimal_text_bytes_total": sum(len((" " + words[label]).encode()) for _, label in examples),
        "receiver_gate": (
            full / n >= 0.75
            and full > max(scores[key] for key in ("ridge", "shuffled", "mean", "no_message"))
            and p < 0.0125
        ),
        "compression_gate": compressed / n >= 0.75 and compressed >= full - math.floor(0.02 * n),
        "beats_minimal_text_accuracy": full > scores["minimal_text"],
    }


def extract(model, examples):
    with torch.no_grad():
        x = v1.states(model[0], model[1], examples)
    return x, torch.tensor([label for _, label in examples]), examples


def main():
    torch.set_num_threads(2)
    torch.manual_seed(20261212)
    prior = set(v3.TRAIN) | set(v3.TEST) | set(v1.TEST_OBJECTS) | {"vase", "scarf", "umbrella", "bench"}
    assert not prior.intersection(VALIDATION + TEST)
    assert not set(VALIDATION).intersection(TEST)
    models = [v1.load(model) for model in v1.MODELS]
    results = []
    for i, task in enumerate(v3.TASKS):
        _, words, train_templates, previous_test, _, _ = task
        val_templates, test_templates = VALIDATION_TEMPLATES[i], TEST_TEMPLATES[i]
        assert len(set(train_templates + previous_test + val_templates + test_templates)) == len(
            train_templates + previous_test + val_templates + test_templates
        )
        train = v3.fixtures(v3.TRAIN, train_templates, words)
        validation = v3.fixtures(VALIDATION, val_templates, words)
        test = v3.fixtures(TEST, test_templates, words)
        for a, b in ((0, 1), (1, 0)):
            results.append(
                evaluate(
                    models[a],
                    models[b],
                    task,
                    extract(models[a], train),
                    extract(models[a], validation),
                    extract(models[a], test),
                )
            )
    print(
        json.dumps(
            {
                "scope": "task-specific receiver-loss training through frozen native transformer layers",
                "test_design": "disjoint training, validation and new test objects/templates; not externally blind",
                "wire_scope": "local serialized int8 payload; no network or authentication",
                "production_qualified": False,
                "models": v1.MODELS,
                "results": results,
                "all_receiver_gates": all(r["receiver_gate"] for r in results),
                "all_compression_gates": all(r["compression_gate"] for r in results),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
