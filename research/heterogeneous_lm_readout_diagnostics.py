"""Separate sender information, receiver readout and message cost on fresh fixtures."""

import importlib.util
import json
import math
from pathlib import Path

import torch

spec = importlib.util.spec_from_file_location("bridge_v3", Path(__file__).with_name("heterogeneous_lm_nonlinear_bridge.py"))
if spec is None or spec.loader is None:
    raise RuntimeError("missing earlier bridge")
v3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v3)
v1 = v3.v1

VALIDATION = ("brush", "pillow", "mirror", "jar")
TEST = ("spade", "towel", "shell", "clock", "bowl", "brick")
EXTRA_TRAIN = ("sock", "fork", "ladder", "ring", "buckle", "pan")
NEW_TRAIN = (
    ("The {obj} has a {color} surface. Its hue is", "The {obj} was painted {color}. Shade:"),
    ("A collection includes {color} units of {obj}. Total:", "The shipment has {color} copies of {obj}. Count:"),
)
VAL_TEMPLATES = (
    ("The {obj} appears in a {color} shade. Color:",),
    ("A delivery holds {color} units of {obj}. Number:",),
)
TEST_TEMPLATES = (
    ("The {obj} has been colored {color}. Hue:", "A {color} finish covers the {obj}. Its shade is"),
    ("The order includes exactly {color} units of {obj}. Count:", "Quantity recorded for {obj}: {color}. Total:"),
)
CONTEXTS = (
    (("The color is", "."), ("The object is", ". Its color is"), ("Color:", "."), ("", "")),
    (("The count is", "."), ("The quantity is", ". The count is"), ("Number:", "."), ("", "")),
)
FEATURES = ("last", "mean", "middle_last", "middle_mean")


def extract(model_tuple, examples):
    model, tokenizer, _ = model_tuple
    features = {name: [] for name in FEATURES}
    for prompt, _ in examples:
        ids = tokenizer(prompt, return_tensors="pt", add_special_tokens=False).input_ids
        hidden = model(ids, output_hidden_states=True, use_cache=False).hidden_states
        for name, layer, pool in (
            ("last", hidden[-1], "last"),
            ("mean", hidden[-1], "mean"),
            ("middle_last", hidden[len(hidden) // 2], "last"),
            ("middle_mean", hidden[len(hidden) // 2], "mean"),
        ):
            vector = layer[0, -1] if pool == "last" else layer[0].mean(0)
            features[name].append(vector)
    return {name: torch.stack(rows) for name, rows in features.items()}


def fit(x, labels, classes, strength):
    mean = x.mean(0)
    scale = (x - mean).square().mean().sqrt().clamp_min(1e-8)
    normalized = (x - mean) / scale
    gram = normalized @ normalized.T
    targets = torch.nn.functional.one_hot(labels, classes).float()
    penalty = (strength * gram.diag().mean()).clamp_min(1e-8)
    dual = torch.linalg.solve(gram + penalty * torch.eye(len(x)), targets - targets.mean(0))
    weight = normalized.T @ dual

    def predict(rows):
        return ((rows - mean) / scale) @ weight + targets.mean(0)

    return predict


def receiver_logits(receiver, words, context, soft):
    model, tokenizer, _ = receiver
    embedding = model.get_input_embeddings()
    prefix, suffix = context
    p = embedding(torch.tensor(tokenizer.encode(prefix, add_special_tokens=False), dtype=torch.long)).unsqueeze(0)
    s = embedding(torch.tensor(tokenizer.encode(suffix, add_special_tokens=False), dtype=torch.long)).unsqueeze(0)
    ids = v3.candidate_ids(tokenizer, words)
    results = []
    for chunk in soft.split(16):
        n = len(chunk)
        inputs = torch.cat((p.expand(n, -1, -1), chunk.unsqueeze(1), s.expand(n, -1, -1)), dim=1)
        results.append(model(inputs_embeds=inputs, use_cache=False).logits[:, -1, ids])
    logits = torch.cat(results)
    if not torch.isfinite(logits).all():
        raise ValueError("nonfinite receiver output")
    return logits


def evaluate(sender, receiver, task_index, task, train, validation, test):
    name, words, _, _, _, _ = task
    classes = len(words)
    labels = [torch.tensor([label for _, label in examples]) for examples in (train, validation, test)]
    train_y, val_y, test_y = labels
    train_x, val_x, test_x = [extract(sender, examples) for examples in (train, validation, test)]
    candidates = []
    for feature in FEATURES:
        for penalty in (0.001, 0.01, 0.1):
            predict = fit(train_x[feature], train_y, classes, penalty)
            correct = int(predict(val_x[feature]).argmax(-1).eq(val_y).sum())
            candidates.append((correct, feature, penalty, predict))
    val_correct, feature, penalty, probe = max(candidates, key=lambda item: item[0])
    model, tokenizer, _ = receiver
    embedding = model.get_input_embeddings()
    ids = v3.candidate_ids(tokenizer, words)
    prototypes = embedding(ids)
    # Select only on gold-label validation examples, never on test outcomes.
    contexts = CONTEXTS[task_index]
    oracle_val = [
        int(receiver_logits(receiver, words, context, prototypes[val_y]).argmax(-1).eq(val_y).sum())
        for context in contexts
    ]
    selected = max(range(len(contexts)), key=lambda i: oracle_val[i])
    context = contexts[selected]
    predicted = probe(test_x[feature])
    hard = predicted.argmax(-1)
    posterior = predicted.softmax(-1)
    soft = posterior @ prototypes
    # Label-conditional hard message is a diagnostic conventional baseline, not latent transfer.
    hard_logits = receiver_logits(receiver, words, context, prototypes[hard])
    soft_logits = receiver_logits(receiver, words, context, soft)
    oracle = receiver_logits(receiver, words, context, prototypes[test_y])
    original = model.get_output_embeddings()(v1.states(model, tokenizer, test))[:, ids]
    shuffled = soft.reshape(-1, classes, soft.shape[-1]).roll(1, 1).reshape_as(soft)
    predictions = {
        "sender_probe": hard,
        "predicted_label_receiver": hard_logits.argmax(-1),
        "soft_posterior_receiver": soft_logits.argmax(-1),
        "gold_label_oracle": oracle.argmax(-1),
        "original_text": original.argmax(-1),
        "shuffled_soft": receiver_logits(receiver, words, context, shuffled).argmax(-1),
        "mean_soft": receiver_logits(receiver, words, context, soft.mean(0).expand_as(soft)).argmax(-1),
    }
    counts = {key: int(value.eq(test_y).sum()) for key, value in predictions.items()}
    n = len(test_y)
    payload = sum(len((" " + words[int(label)]).encode()) for label in hard)
    return {
        "task": name,
        "sender": sender[0].config.model_type,
        "receiver": model.config.model_type,
        "train_cases": len(train),
        "validation_cases": len(validation),
        "test_cases": n,
        "feature": feature,
        "ridge_penalty": penalty,
        "validation_probe_correct": val_correct,
        "receiver_context": list(context),
        "validation_oracle_correct": oracle_val,
        "test_correct": counts,
        "sender_feature_fp32_bytes": test_x[feature].shape[1] * 4,
        "predicted_label_text_bytes_total": payload,
        "packed_label_bits_per_case": math.ceil(math.log2(classes)),
        "soft_posterior_fp32_bytes": classes * 4,
        "payload_scope": "message payload only; task/schema/framing/transport excluded",
        "sender_diagnostic_gate": counts["sender_probe"] / n >= 0.75,
        "receiver_oracle_gate": counts["gold_label_oracle"] / n >= 0.75,
        "soft_diagnostic_gate": (
            counts["soft_posterior_receiver"] / n >= 0.75
            and counts["soft_posterior_receiver"] > max(counts["shuffled_soft"], counts["mean_soft"])
        ),
    }


def main():
    torch.set_num_threads(2)
    prior = set(v3.TRAIN) | set(v3.TEST) | set(v1.TEST_OBJECTS) | {
        "vase",
        "scarf",
        "umbrella",
        "bench",
        "broom",
        "suitcase",
        "tray",
        "jug",
        "stool",
        "napkin",
        "glove",
        "bin",
        "rug",
        "mug",
        "coin",
        "plate",
        "rope",
        "shoe",
    }
    fresh = EXTRA_TRAIN + VALIDATION + TEST
    assert len(set(fresh)) == len(fresh) and not prior.intersection(fresh)
    with torch.inference_mode():
        models = [v1.load(model) for model in v1.MODELS]
        results = []
        for i, task in enumerate(v3.TASKS):
            _, words, train_templates, _, _, _ = task
            train = v3.fixtures(v3.TRAIN, train_templates, words) + v3.fixtures(EXTRA_TRAIN, NEW_TRAIN[i], words)
            validation = v3.fixtures(VALIDATION, VAL_TEMPLATES[i], words)
            test = v3.fixtures(TEST, TEST_TEMPLATES[i], words)
            for a, b in ((0, 1), (1, 0)):
                results.append(evaluate(models[a], models[b], i, task, train, validation, test))
    print(
        json.dumps(
            {
                "scope": "task-supervised readout diagnostics, not direct general-purpose neural communication",
                "selection": "sender features, ridge penalty and receiver context selected on validation only",
                "production_qualified": False,
                "models": v1.MODELS,
                "results": results,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
