"""Frozen heterogeneous language-model output-head bridge; fictional color task."""

import hashlib
import json
import struct
from pathlib import Path

import torch
from huggingface_hub import snapshot_download
from transformers import AutoModelForCausalLM, AutoTokenizer

MODELS = (
    (
        "HuggingFaceTB/SmolLM2-135M-Instruct",
        "1aa2c784701448c41116d0470738b551c29a99d2",
        "5af571cbf074e6d21a03528d2330792e532ca608f24ac70a143f6b369968ab8c",
    ),
    (
        "distilbert/distilgpt2",
        "2290a62682d06624634c1f46a6ad5be0f47f38aa",
        "e1ff18884359fe8beb795a5f414feb85a6ce3d929ad019c0d958c039d2b94a1b",
    ),
)
COLORS = ("red", "blue", "green", "yellow", "black", "white", "orange", "purple")
TRAIN_OBJECTS = (
    "box",
    "chair",
    "label",
    "book",
    "bag",
    "cup",
    "door",
    "hat",
    "bottle",
    "card",
    "table",
    "pencil",
)
TEST_OBJECTS = ("lantern", "helmet", "bucket", "flag")
TRAIN_TEMPLATES = (
    "The fictional {obj} is {color}. The color is",
    "In the example, a {color} {obj} appears. Its color is",
)
TEST_TEMPLATE = "Imagine a {obj} painted {color}. The color of that object is"


def load(spec):
    name, revision, digest = spec
    path = Path(
        snapshot_download(
            name,
            revision=revision,
            token=False,
            allow_patterns=[
                "config.json",
                "generation_config.json",
                "tokenizer.json",
                "tokenizer_config.json",
                "special_tokens_map.json",
                "model.safetensors",
                "vocab.json",
                "merges.txt",
                "LICENSE",
                "README.md",
            ],
        )
    )
    with (path / "model.safetensors").open("rb") as handle:
        if hashlib.file_digest(handle, "sha256").hexdigest() != digest:
            raise ValueError("weight digest mismatch")
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(
        path,
        local_files_only=True,
        trust_remote_code=False,
        use_safetensors=True,
        torch_dtype=torch.float32,
        attn_implementation="eager",
    ).eval()
    model.requires_grad_(False)
    ids = [tokenizer.encode(" " + color, add_special_tokens=False) for color in COLORS]
    if any(len(item) != 1 for item in ids) or len({item[0] for item in ids}) != len(COLORS):
        raise ValueError("candidate tokenization incompatible")
    return model, tokenizer, torch.tensor([item[0] for item in ids])


def fixtures(objects, templates):
    return [
        (template.format(obj=obj, color=color), label)
        for template in templates
        for obj in objects
        for label, color in enumerate(COLORS)
    ]


def states(model, tokenizer, examples):
    rows = []
    for prompt, _ in examples:
        ids = tokenizer(prompt, return_tensors="pt", add_special_tokens=False).input_ids
        output = model(ids, output_hidden_states=True, use_cache=False)
        hidden = output.hidden_states[-1][0, -1].clone()
        if not torch.allclose(model.get_output_embeddings()(hidden), output.logits[0, -1], atol=0.001, rtol=0.001):
            raise AssertionError("output-head identity mismatch")
        rows.append(hidden)
    return torch.stack(rows)


def transfer(sender, receiver, train_x, train_y, test_x, test_y, labels, test_prompts):
    model, tokenizer, ids = receiver
    mx, my = train_x.mean(0), train_y.mean(0)
    x, y = train_x - mx, train_y - my
    # Fixed ridge penalty scaled by mean training Gram diagonal; no test tuning.
    gram = x @ x.T
    penalty = 0.01 * gram.diag().mean()
    projector = x.T @ torch.linalg.solve(gram + penalty * torch.eye(len(x)), y)
    if not torch.isfinite(projector).all():
        raise AssertionError("nonfinite projector")
    width = test_x.shape[1]
    # Serialize only the sender's final hidden vector; no text/token IDs in this path.
    packets = [struct.pack(f"<{width}f", *row.tolist()) for row in test_x]
    restored = torch.tensor([struct.unpack(f"<{width}f", packet) for packet in packets])
    projected = (restored - mx) @ projector + my
    head = model.get_output_embeddings()
    text_logits = head(test_y)
    latent_logits = head(projected)
    no_context = states(model, tokenizer, [("The color is", 0)])[0]
    controls = {
        "text": text_logits,
        "latent": latent_logits,
        "shuffled_latent": head(
            projected.reshape(-1, len(COLORS), projected.shape[-1]).roll(1, 1).reshape_as(projected)
        ),
        "mean_state": head(my.expand_as(projected)),
        "no_message": head(no_context.expand_as(projected)),
    }
    results = {}
    for name, logits in controls.items():
        if not torch.isfinite(logits).all():
            raise AssertionError("nonfinite scores")
        results[name] = {
            "gold_correct": int(logits[:, ids].argmax(-1).eq(labels).sum()),
            "text_top1_agreement": int(logits.argmax(-1).eq(text_logits.argmax(-1)).sum()),
        }
    latent = results["latent"]["gold_correct"]
    qualified = latent > max(results[k]["gold_correct"] for k in ("shuffled_latent", "mean_state", "no_message"))
    qualified = qualified and latent >= 16
    return {
        "sender_architecture": sender[0].config.model_type,
        "receiver_architecture": model.config.model_type,
        "sender_width": width,
        "receiver_width": test_y.shape[1],
        "projector_parameters": projector.numel() + my.numel(),
        "raw_latent_bytes_per_case": len(packets[0]),
        "utf8_text_bytes_total": sum(len(prompt.encode("utf-8")) for prompt, _ in test_prompts),
        "cases": len(labels),
        "methods": results,
        "heldout_task_gate": qualified,
    }


def main():
    torch.set_num_threads(2)
    torch.manual_seed(20261211)
    train = fixtures(TRAIN_OBJECTS, TRAIN_TEMPLATES)
    test = fixtures(TEST_OBJECTS, (TEST_TEMPLATE,))
    assert not set(TRAIN_OBJECTS) & set(TEST_OBJECTS)
    assert not {p for p, _ in train} & {p for p, _ in test}
    labels = torch.tensor([label for _, label in test])
    with torch.inference_mode():
        models = [load(spec) for spec in MODELS]
        assert models[0][0].config.model_type != models[1][0].config.model_type
        train_states = [states(m, t, train) for m, t, _ in models]
        test_states = [states(m, t, test) for m, t, _ in models]
        directions = []
        for a, b in ((0, 1), (1, 0)):
            result = transfer(
                models[a],
                models[b],
                train_states[a],
                train_states[b],
                test_states[a],
                test_states[b],
                labels,
                test,
            )
            result.update({"sender": MODELS[a][0], "receiver": MODELS[b][0]})
            directions.append(result)
    print(
        json.dumps(
            {
                "models": MODELS,
                "train_cases": len(train),
                "heldout_cases_per_direction": len(test),
                "scope": "final hidden state to frozen receiver LM head; no receiver transformer-layer or KV injection",
                "task": "eight-way fictional color recall; held-out objects and prompt template; not blind",
                "production_qualified": False,
                "directions": directions,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
