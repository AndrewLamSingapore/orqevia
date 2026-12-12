"""Learn receiver-specific soft codebooks, with explicit discrete-message controls."""

import copy
import importlib.util
import json
import struct
from pathlib import Path

import torch
from torch import nn

spec = importlib.util.spec_from_file_location(
    "diagnostics", Path(__file__).with_name("heterogeneous_lm_readout_diagnostics.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing readout diagnostics")
diag = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diag)
v3, v1 = diag.v3, diag.v1

VALIDATION = ("bottlecap", "curtain", "comb", "notebook")
TEST = ("hammer", "mat", "key", "cloth", "bucket lid", "stapler")
VAL_TEMPLATES = (
    ("A {color} coating is on the {obj}. Shade:",),
    ("There are {color} units of {obj} in stock. Count:",),
)
TEST_TEMPLATES = (
    ("The {obj} has a coat of {color}. Color:", "The shade of the {obj} is {color}. Its hue is"),
    ("The manifest lists {color} units of {obj}. Total:", "The number of {obj} units is {color}. Count:"),
)


def quantize(rows):
    decoded = []
    for row in rows:
        codes = (row * 255).round().clamp(0, 255).to(torch.uint8).tolist()
        packet = struct.pack(f"<{len(codes)}B", *codes)
        weights = torch.tensor(list(packet), dtype=rows.dtype)
        decoded.append(weights / weights.sum().clamp_min(1))
    return torch.stack(decoded)


def evaluate(sender, receiver, task_index, task, train, validation, test):
    name, words, _, _, _, _ = task
    classes = len(words)
    train_y, val_y, test_y = [
        torch.tensor([label for _, label in examples]) for examples in (train, validation, test)
    ]
    with torch.no_grad():
        train_x, val_x, test_x = [diag.extract(sender, examples) for examples in (train, validation, test)]
        candidates = []
        for feature in diag.FEATURES:
            for penalty in (0.001, 0.01, 0.1):
                probe = diag.fit(train_x[feature], train_y, classes, penalty)
                score = int(probe(val_x[feature]).argmax(-1).eq(val_y).sum())
                candidates.append((score, feature, penalty, probe))
        _, feature, penalty, probe = max(candidates, key=lambda row: row[0])
        train_scores, val_scores, test_scores = [probe(x[feature]) for x in (train_x, val_x, test_x)]
        temperature = min(
            (1.0, 4.0, 8.0, 16.0),
            key=lambda t: float(nn.functional.cross_entropy(val_scores * t, val_y)),
        )
        train_p, val_p, test_p = [(x * temperature).softmax(-1) for x in (train_scores, val_scores, test_scores)]
        train_q, val_q, test_q = [quantize(x) for x in (train_p, val_p, test_p)]
        model, tokenizer, _ = receiver
        model.requires_grad_(False)
        ids = v3.candidate_ids(tokenizer, words)
        initial = model.get_input_embeddings()(ids).detach().clone()
        context = diag.CONTEXTS[task_index][1]
        scale = initial.square().mean().sqrt().clamp_min(1e-8)

    torch.manual_seed(20261212)
    residual = nn.Parameter(torch.zeros_like(initial))
    optimizer = torch.optim.AdamW([residual], lr=0.03, weight_decay=0.01)

    def codebook():
        return initial + residual * scale

    def logits(rows):
        return diag.receiver_logits(receiver, words, context, rows)

    @torch.no_grad()
    def accuracy(rows, labels):
        return int(logits(rows).argmax(-1).eq(labels).sum())

    @torch.no_grad()
    def selection():
        code = codebook()
        return min(accuracy(val_p @ code, val_y), accuracy(val_q @ code, val_y))

    best = copy.deepcopy(residual.detach())
    best_score = selection()
    selected_step = 0
    for step in range(1, 101):
        idx = torch.randperm(len(train_y))[:8]
        optimizer.zero_grad()
        code = codebook()
        loss = (
            nn.functional.cross_entropy(logits(code), torch.arange(classes))
            + nn.functional.cross_entropy(logits(train_p[idx] @ code), train_y[idx])
            + nn.functional.cross_entropy(logits(train_q[idx] @ code), train_y[idx])
        ) / 3
        loss = loss + 0.01 * residual.square().mean()
        loss.backward()
        nn.utils.clip_grad_norm_([residual], 1.0, error_if_nonfinite=True)
        optimizer.step()
        if step % 20 == 0:
            score = selection()
            if score > best_score:
                best = copy.deepcopy(residual.detach())
                best_score, selected_step = score, step

    with torch.no_grad():
        residual.copy_(best)
        code = codebook()
        hard = test_p.argmax(-1)
        # Actual local one-byte label serialization, not network transport.
        decoded = torch.tensor([struct.unpack("B", struct.pack("B", int(x)))[0] for x in hard])
        shuffled = test_q.reshape(-1, classes, classes).roll(1, 1).reshape_as(test_q)
        methods = {
            "sender_probe": hard,
            "native_label_oracle": logits(initial[test_y]).argmax(-1),
            "learned_code_oracle": logits(code[test_y]).argmax(-1),
            "native_hard_label": logits(initial[decoded]).argmax(-1),
            "learned_hard_label": logits(code[decoded]).argmax(-1),
            "native_soft": logits(test_p @ initial).argmax(-1),
            "learned_soft": logits(test_p @ code).argmax(-1),
            "learned_uint8": logits(test_q @ code).argmax(-1),
            "shuffled_uint8": logits(shuffled @ code).argmax(-1),
            "mean_uint8": logits(test_q.mean(0).expand_as(test_q) @ code).argmax(-1),
            "original_text": model.get_output_embeddings()(v1.states(model, tokenizer, test))[:, ids].argmax(-1),
        }
    counts = {key: int(pred.eq(test_y).sum()) for key, pred in methods.items()}
    n = len(test_y)
    hard_gate = counts["learned_hard_label"] / n >= 0.75
    soft_gate = (
        counts["learned_uint8"] / n >= 0.75
        and counts["learned_uint8"] > max(counts["shuffled_uint8"], counts["mean_uint8"])
    )
    return {
        "task": name,
        "sender": sender[0].config.model_type,
        "receiver": model.config.model_type,
        "feature": feature,
        "ridge_penalty": penalty,
        "temperature_multiplier": temperature,
        "selected_step": selected_step,
        "validation_worst_mode_correct": best_score,
        "cases": n,
        "correct": counts,
        "hard_payload_bytes": 1,
        "uint8_posterior_payload_bytes": classes,
        "fp32_posterior_payload_bytes": classes * 4,
        "receiver_codebook_parameters": residual.numel(),
        "learned_oracle_gate": counts["learned_code_oracle"] / n >= 0.75,
        "hard_label_gate": hard_gate,
        "soft_label_gate": soft_gate,
        "soft_retention_gate": counts["learned_uint8"] >= counts["learned_soft"] - 1,
        "soft_beats_hard": counts["learned_uint8"] > counts["learned_hard_label"],
    }


def main():
    torch.set_num_threads(2)
    prior = set(v3.TRAIN) | set(v3.TEST) | set(v1.TEST_OBJECTS) | set(diag.EXTRA_TRAIN + diag.VALIDATION + diag.TEST)
    prior |= {"vase", "scarf", "umbrella", "bench", "broom", "suitcase", "tray", "jug"}
    prior |= {"stool", "napkin", "glove", "bin", "rug", "mug", "coin", "plate", "rope", "shoe"}
    assert not prior.intersection(VALIDATION + TEST)
    assert len(set(VALIDATION + TEST)) == len(VALIDATION + TEST)
    models = [v1.load(model) for model in v1.MODELS]
    results = []
    for i, task in enumerate(v3.TASKS):
        _, words, train_templates, _, _, _ = task
        train = v3.fixtures(v3.TRAIN, train_templates, words)
        train += v3.fixtures(diag.EXTRA_TRAIN, diag.NEW_TRAIN[i], words)
        validation = v3.fixtures(VALIDATION, VAL_TEMPLATES[i], words)
        test = v3.fixtures(TEST, TEST_TEMPLATES[i], words)
        for a, b in ((0, 1), (1, 0)):
            results.append(evaluate(models[a], models[b], i, task, train, validation, test))
    print(
        json.dumps(
            {
                "scope": "supervised eight-class receiver codebooks; frozen native layers; not general latent transfer",
                "payload_scope": "local message bytes only; shared labels, codebooks and framing excluded",
                "production_qualified": False,
                "models": v1.MODELS,
                "results": results,
                "all_soft_label_gates": all(row["soft_label_gate"] for row in results),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
