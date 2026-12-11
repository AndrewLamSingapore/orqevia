"""Task-supervised latent-to-input-embedding bridge through frozen receiver layers."""

import importlib.util
import json
import struct
from pathlib import Path

import torch

spec = importlib.util.spec_from_file_location(
    "bridge_v1", Path(__file__).with_name("heterogeneous_lm_bridge.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing frozen model loader")
v1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v1)

OBJECTS = ("vase", "scarf", "umbrella", "bench")
TEMPLATES = (
    "A fictional {obj} has a {color} finish. Its color is",
    "Picture the {obj}; it has been colored {color}. Its hue is",
)


def evaluate(sender, receiver, train_x, test_x, labels, training_labels, test):
    model, tokenizer, ids = receiver
    embedding = model.get_input_embeddings()
    y = embedding(ids[training_labels])
    mx, my = train_x.mean(0), y.mean(0)
    x = train_x - mx
    gram = x @ x.T
    ridge = 0.01 * gram.diag().mean()
    projector = x.T @ torch.linalg.solve(gram + ridge * torch.eye(len(x)), y - my)
    width = test_x.shape[1]
    packets = [struct.pack(f"<{width}f", *row.tolist()) for row in test_x]
    restored = torch.tensor([struct.unpack(f"<{width}f", p) for p in packets])
    mapped = (restored - mx) @ projector + my
    if not torch.isfinite(mapped).all():
        raise ValueError("nonfinite projected input")
    prefix_ids = tokenizer.encode("The object is", add_special_tokens=False)
    suffix_ids = tokenizer.encode(". Its color is", add_special_tokens=False)
    prefix = embedding(torch.tensor(prefix_ids)).unsqueeze(0)
    suffix = embedding(torch.tensor(suffix_ids)).unsqueeze(0)

    def logits(soft):
        count = soft.shape[0]
        inputs = torch.cat(
            (prefix.expand(count, -1, -1), soft.unsqueeze(1), suffix.expand(count, -1, -1)),
            dim=1,
        )
        return model(inputs_embeds=inputs, use_cache=False).logits[:, -1, :]

    full_text = v1.states(model, tokenizer, test)
    neutral_ids = tokenizer("The object has an unknown color. Its color is", return_tensors="pt").input_ids
    neutral = model(neutral_ids, use_cache=False).logits[:, -1, :].expand(len(labels), -1)
    shuffled = mapped.reshape(-1, len(v1.COLORS), mapped.shape[-1]).roll(1, 1).reshape_as(mapped)
    methods = {
        "latent": logits(mapped),
        "shuffled_latent": logits(shuffled),
        "mean_embedding": logits(my.expand_as(mapped)),
        "no_message": neutral,
        "equivalent_text": logits(embedding(ids[labels])),
        "original_text": model.get_output_embeddings()(full_text),
    }
    results = {}
    for name, values in methods.items():
        if not torch.isfinite(values).all():
            raise ValueError("nonfinite output")
        results[name] = int(values[:, ids].argmax(-1).eq(labels).sum())
    gate = results["latent"] >= 32 and results["latent"] > max(
        results[name] for name in ("shuffled_latent", "mean_embedding", "no_message")
    )
    return {
        "sender": sender[0].config.model_type,
        "receiver": model.config.model_type,
        "cases": len(labels),
        "gold_correct": results,
        "heldout_task_gate": gate,
        "wire_bytes_per_case": len(packets[0]),
        "projector_parameters": projector.numel() + mx.numel() + my.numel(),
    }


def main():
    torch.set_num_threads(2)
    torch.manual_seed(20261211)
    train = v1.fixtures(v1.TRAIN_OBJECTS, v1.TRAIN_TEMPLATES)
    test = v1.fixtures(OBJECTS, TEMPLATES)
    assert not set(OBJECTS) & (set(v1.TRAIN_OBJECTS) | set(v1.TEST_OBJECTS))
    assert not set(TEMPLATES) & (set(v1.TRAIN_TEMPLATES) | {v1.TEST_TEMPLATE})
    train_labels = torch.tensor([label for _, label in train])
    labels = torch.tensor([label for _, label in test])
    with torch.inference_mode():
        models = [v1.load(model) for model in v1.MODELS]
        directions = []
        for a, b in ((0, 1), (1, 0)):
            train_x = v1.states(models[a][0], models[a][1], train)
            test_x = v1.states(models[a][0], models[a][1], test)
            directions.append(
                evaluate(models[a], models[b], train_x, test_x, labels, train_labels, test)
            )
    print(
        json.dumps(
            {
                "train_cases": len(train),
                "heldout_cases_per_direction": len(test),
                "scope": "supervised color-token embedding target; frozen receiver transformer layers execute",
                "task": "new heldout objects and templates, shared color labels; exploratory follow-up, not blind",
                "production_qualified": False,
                "directions": directions,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
