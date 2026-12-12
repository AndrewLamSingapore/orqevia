"""Integrate fixed input-layer numerical extraction and receiver codebooks on fresh fixtures."""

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
count_spec = importlib.util.spec_from_file_location("count", Path(__file__).with_name("heterogeneous_lm_count_extraction.py"))
if count_spec is None or count_spec.loader is None:
    raise RuntimeError("missing numerical extractor")
count = importlib.util.module_from_spec(count_spec)
count_spec.loader.exec_module(count)

VALIDATION = ("pulley", "hinge", "spool", "magnet")
TEST = ("clamp", "nail", "cork", "chain link", "spring", "knob")
VAL_PATTERNS = (
    "The batch of {obj} contains {number} individual units. Count:",
    "Recorded stock of {obj} equals {number} pieces. Total:",
)
TEST_PATTERNS = (
    "In storage there are {number} units of {obj}. Quantity:",
    "The consignment of {obj} consists of {number} pieces. Count:",
    "Inventory for {obj} shows {number} items. Number:",
    "The total number of {obj} units is {number}. Total:",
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
        train_x, val_x, test_x = [count.extract(sender, examples) for examples in (train, validation, test)]
        feature, penalty = "input_mean", 0.001
        probe = diag.fit(train_x[feature], train_y, classes, penalty)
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
            "lexical_text": torch.tensor([count.lexical(text) for text, _ in test]),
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
    families = []
    block = len(TEST) * classes
    for index, pattern in enumerate(TEST_PATTERNS):
        selection_slice = slice(index * block, (index + 1) * block)
        family_counts = {
            key: int(pred[selection_slice].eq(test_y[selection_slice]).sum())
            for key, pred in methods.items()
        }
        families.append({"pattern": pattern, "cases": block, "correct": family_counts})
    hard_gate = counts["learned_hard_label"] / n >= 0.75
    hard_family_gate = all(row["correct"]["learned_hard_label"] / block >= 0.75 for row in families)
    soft_family_gate = all(row["correct"]["learned_uint8"] / block >= 0.75 for row in families)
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
        "per_template": families,
        "hard_family_gate": hard_family_gate,
        "soft_family_gate": soft_family_gate,
        "hard_payload_bytes": 1,
        "uint8_posterior_payload_bytes": classes,
        "fp32_posterior_payload_bytes": classes * 4,
        "receiver_codebook_parameters": residual.numel(),
        "learned_oracle_gate": counts["learned_code_oracle"] / n >= 0.75,
        "hard_label_gate": hard_gate,
        "soft_label_gate": soft_gate,
        "soft_retention_gate": counts["learned_uint8"] >= counts["learned_soft"] - int(0.02 * n),
        "soft_beats_hard": counts["learned_uint8"] > counts["learned_hard_label"],
    }


def main():
    torch.set_num_threads(2)
    prior = set(count.TRAIN_OBJECTS + count.VAL_OBJECTS + count.TEST_OBJECTS)
    prior |= set(v3.TRAIN) | set(v3.TEST) | set(v1.TEST_OBJECTS)
    prior |= set(diag.EXTRA_TRAIN + diag.VALIDATION + diag.TEST)
    assert not prior.intersection(VALIDATION + TEST)
    assert len(set(VALIDATION + TEST)) == len(VALIDATION + TEST)
    assert not set(count.TRAIN_PATTERNS + count.VAL_PATTERNS + count.TEST_PATTERNS).intersection(
        VAL_PATTERNS + TEST_PATTERNS
    )
    train = count.examples(count.TRAIN_OBJECTS, count.TRAIN_PATTERNS)
    validation = count.examples(VALIDATION, VAL_PATTERNS)
    test = count.examples(TEST, TEST_PATTERNS)
    models = [v1.load(model) for model in v1.MODELS]
    task = v3.TASKS[1]
    results = [
        evaluate(models[a], models[b], 1, task, train, validation, test)
        for a, b in ((0, 1), (1, 0))
    ]
    print(
        json.dumps(
            {
                "scope": "explicit eight-label number recognition through frozen receiver layers",
                "selection": "fixed input_mean ridge 0.001 from prior study; calibration and codebook validation only",
                "payload_scope": "local message bytes only; shared labels, codebooks and framing excluded",
                "production_qualified": False,
                "models": v1.MODELS,
                "results": results,
                "all_hard_gates": all(row["hard_label_gate"] and row["hard_family_gate"] for row in results),
                "all_soft_gates": all(
                    row["soft_label_gate"] and row["soft_family_gate"] and row["soft_retention_gate"]
                    for row in results
                ),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
