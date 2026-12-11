"""Supervised heterogeneous cache synthesis from pooled native sender KV features."""

import importlib.util
import json
import struct
from pathlib import Path

import torch
from transformers import DynamicCache

spec = importlib.util.spec_from_file_location(
    "native", Path(__file__).with_name("heterogeneous_kv_native_baseline.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing native cache baseline")
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
v1 = native.v1

OBJECTS = ("coin", "plate", "rope", "shoe")
TEMPLATES = (
    "The {obj} was given a {color} coating. Its color is",
    "Imagine a {color} {obj} on display. Its hue is",
)
SUFFIX = " Its color is"


def legacy(cache):
    return cache.to_legacy_cache() if hasattr(cache, "to_legacy_cache") else cache


def extract(model_tuple, examples):
    model, tokenizer, _ = model_tuple
    rows = []
    for text, _ in examples:
        ids = tokenizer(text, return_tensors="pt", add_special_tokens=False).input_ids
        layers = legacy(model(ids, use_cache=True).past_key_values)
        rows.append(torch.cat([t.mean(dim=2).reshape(-1) for pair in layers for t in pair]))
    return torch.stack(rows)


def roundtrip(rows):
    width = rows.shape[1]
    packets = [struct.pack(f"<{width}f", *row.tolist()) for row in rows]
    return torch.tensor([struct.unpack(f"<{width}f", packet) for packet in packets]), len(packets[0])


def targets(receiver):
    model, tokenizer, _ = receiver
    vectors = []
    lengths = set()
    for color in v1.COLORS:
        ids = tokenizer(f"The object is {color}.", return_tensors="pt", add_special_tokens=False).input_ids
        lengths.add(ids.shape[1])
        layers = legacy(model(ids, use_cache=True).past_key_values)
        vectors.append(torch.cat([t.reshape(-1) for pair in layers for t in pair]))
    if len(lengths) != 1:
        raise ValueError("target prefix token lengths differ")
    return torch.stack(vectors), lengths.pop()


def receiver_cache(vector, config, length):
    shape = native.shape_for(config, length)
    block = shape[0] * shape[1] * shape[2] * shape[3]
    pieces = vector.split(block)
    if len(pieces) != config.num_hidden_layers * 2 or any(piece.numel() != block for piece in pieces):
        raise ValueError("invalid mapped cache shape")
    layers = tuple((pieces[i].reshape(shape), pieces[i + 1].reshape(shape)) for i in range(0, len(pieces), 2))
    if config.model_type == "llama":
        return DynamicCache.from_legacy_cache(layers)
    if config.model_type == "gpt2":
        return layers
    raise ValueError("unsupported receiver")


def evaluate(sender, receiver, receiver_spec, train, test):
    model, tokenizer, ids = receiver
    x = extract(sender, train)
    test_x, source_bytes = roundtrip(extract(sender, test))
    labels = torch.tensor([label for _, label in train])
    gold = torch.tensor([label for _, label in test])
    prototypes, length = targets(receiver)
    y = prototypes[labels]
    mx, my = x.mean(0), y.mean(0)
    x = x - mx
    gram = x @ x.T
    penalty = (0.01 * gram.diag().mean()).clamp_min(1e-8)
    weights = torch.linalg.solve(gram + penalty * torch.eye(len(x)), y - my)
    mapped = ((test_x - mx) @ x.T) @ weights + my
    shuffled = mapped.reshape(-1, len(v1.COLORS), mapped.shape[-1]).roll(1, 1).reshape_as(mapped)
    suffix = tokenizer(SUFFIX, return_tensors="pt", add_special_tokens=False).input_ids

    def scores(rows):
        results = []
        sizes = set()
        for row in rows:
            cache = receiver_cache(row, model.config, length)
            packet = native.pack(cache, model.config, receiver_spec, length)
            restored = native.unpack(packet, model.config, receiver_spec)
            logits = model(suffix, past_key_values=restored, use_cache=True).logits[0, -1]
            if not torch.isfinite(logits).all():
                raise ValueError("nonfinite receiver logits")
            results.append(logits)
            sizes.add(len(packet))
        return torch.stack(results), max(sizes)

    reference, _ = scores(prototypes[gold])
    projected, cache_bytes = scores(mapped)
    wrong, _ = scores(shuffled)
    mean, _ = scores(my.expand_as(mapped))
    no_cache = model(suffix, use_cache=False).logits[0, -1].expand_as(reference)
    original = model.get_output_embeddings()(v1.states(model, tokenizer, test))
    methods = {
        "mapped": projected,
        "shuffled": wrong,
        "mean": mean,
        "no_cache": no_cache,
        "native_label_oracle": reference,
        "original_text": original,
    }
    reference_logp = reference.log_softmax(-1)
    results = {}
    for name, logits in methods.items():
        divergence = (reference_logp.exp() * (reference_logp - logits.log_softmax(-1))).sum(-1).mean()
        results[name] = {
            "gold_correct": int(logits[:, ids].argmax(-1).eq(gold).sum()),
            "native_top1_agreement": int(logits.argmax(-1).eq(reference.argmax(-1)).sum()),
            "mean_kl_from_native": float(divergence),
        }
    controls = [results[k] for k in ("shuffled", "mean", "no_cache")]
    result = results["mapped"]
    gate = (
        result["gold_correct"] / len(gold) >= 0.75
        and result["gold_correct"] > max(row["gold_correct"] for row in controls)
        and result["mean_kl_from_native"] < min(row["mean_kl_from_native"] for row in controls)
    )
    return {
        "sender": sender[0].config.model_type,
        "receiver": model.config.model_type,
        "cases": len(gold),
        "source_feature_bytes": source_bytes,
        "receiver_synthesized_cache_bytes": cache_bytes,
        "target_prefix_tokens": length,
        "original_text_bytes_total": sum(len(text.encode()) for text, _ in test),
        "minimal_label_text_bytes_total": sum(len((" " + v1.COLORS[label]).encode()) for _, label in test),
        "methods": results,
        "mapped_cache_gate": gate,
    }


def main():
    torch.set_num_threads(2)
    assert not set(OBJECTS) & (set(v1.TRAIN_OBJECTS) | set(v1.TEST_OBJECTS))
    train = v1.fixtures(v1.TRAIN_OBJECTS, v1.TRAIN_TEMPLATES)
    test = v1.fixtures(OBJECTS, TEMPLATES)
    assert not {p for p, _ in train} & {p for p, _ in test}
    with torch.inference_mode():
        models = [v1.load(model) for model in v1.MODELS]
        results = [
            evaluate(models[a], models[b], v1.MODELS[b], train, test)
            for a, b in ((0, 1), (1, 0))
        ]
    print(
        json.dumps(
            {
                "scope": "supervised fixed-prefix target KV synthesis from pooled sender KV features",
                "limitations": "eight shared labels; not arbitrary cache transfer, blind evaluation or general semantics",
                "production_qualified": False,
                "train_cases": len(train),
                "models": v1.MODELS,
                "all_mapped_cache_gates": all(row["mapped_cache_gate"] for row in results),
                "results": results,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
