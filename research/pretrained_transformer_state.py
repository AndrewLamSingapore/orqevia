"""Isolated pretrained KV transfer lab. Synthetic fixtures only; not production transport."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

MODEL = "distilbert/distilgpt2"
REV = "2290a62682d06624634c1f46a6ad5be0f47f38aa"
WEIGHTS = "e1ff18884359fe8beb795a5f414feb85a6ce3d929ad019c0d958c039d2b94a1b"
PROTOCOL = "orqevia.kv.fp32.v1"
# All prefixes are invented, not product data. Receiver gets only the suffix.
CASES = {
    "orqevia": ("The fictional approval request was rejected because its signature was invalid.", " The decision was"),
    "authority-engine": ("An imaginary shipment arrived on Tuesday, two days after Sunday.", " The arrival day was"),
    "velyqua": (
        "In a fictional aquarium, the water temperature rose from twenty to thirty degrees.",
        " The temperature",
    ),
    "velyqua-website": (
        "A fictional product page offers a research preview, not a commercial service.",
        " The page describes",
    ),
    "the-portal": ("The fictional discussion room agreed to investigate a question about the moon.", " The topic was"),
    "living-worlds": ("In an invented world, the village built a bridge across the river.", " The villagers"),
    "sky-tablet": (
        "A fictional astronomer noted that the moon appeared above the eastern horizon.",
        " The observation",
    ),
    "maxwell-operations-toolkit": (
        "A fictional warehouse counted twelve boxes and dispatched three.",
        " The remaining",
    ),
    "lam-flask-portfolio": (
        "A fictional web application returned an error after receiving an invalid form.",
        " The application",
    ),
    "AndrewLamSingapore": (
        "An imaginary portfolio lists research separately from verified deployments.",
        " The distinction",
    ),
}


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def prepare(root):
    from huggingface_hub import snapshot_download

    path = Path(
        snapshot_download(
            repo_id=MODEL,
            revision=REV,
            allow_patterns=[
                "config.json",
                "model.safetensors",
                "tokenizer.json",
                "tokenizer_config.json",
                "vocab.json",
                "merges.txt",
            ],
        )
    )
    require(sha(path / "model.safetensors") == WEIGHTS, "weight digest mismatch")
    (root / "model-path.txt").write_text(str(path), encoding="utf-8")


def load(root):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.set_num_threads(2)
    torch.manual_seed(0)
    torch.use_deterministic_algorithms(True)
    path = Path((root / "model-path.txt").read_text(encoding="utf-8"))
    require(sha(path / "model.safetensors") == WEIGHTS, "weight digest mismatch")
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    model = AutoModelForCausalLM.from_pretrained(
        path,
        local_files_only=True,
        trust_remote_code=False,
        use_safetensors=True,
        dtype=torch.float32,
        attn_implementation="eager",
    ).eval()
    return torch, tokenizer, model


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, sort_keys=True), encoding="utf-8")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def produce(root, case):
    from safetensors.torch import save_file

    torch, tok, model = load(root)
    prefix = tok(CASES[case][0], return_tensors="pt", add_special_tokens=False).input_ids
    n = prefix.shape[1]
    require(0 < n <= 128, "prefix bound")
    start = time.perf_counter()
    with torch.inference_mode():
        output = model(input_ids=prefix, use_cache=True)
    cache = output.past_key_values
    layers = cache.to_legacy_cache() if hasattr(cache, "to_legacy_cache") else cache
    tensors = {
        f"{i}.{kind}": tensor.detach().cpu().contiguous().clone()
        for i, pair in enumerate(layers)
        for kind, tensor in zip(("k", "v"), pair)
    }
    target = root / "state.safetensors"
    save_file(tensors, str(target))
    write_json(
        root / "manifest.json",
        {
            "protocol": PROTOCOL,
            "model": MODEL,
            "revision": REV,
            "weight_sha256": WEIGHTS,
            "state_sha256": sha(target),
            "prefix_tokens": n,
            "bytes": target.stat().st_size,
            "producer_pid": os.getpid(),
            "producer_seconds": time.perf_counter() - start,
        },
    )


def validate(root, torch, model):
    from safetensors.torch import load_file

    meta = read_json(root / "manifest.json")
    target = root / "state.safetensors"
    require(
        meta["protocol"] == PROTOCOL
        and meta["model"] == MODEL
        and meta["revision"] == REV
        and meta["weight_sha256"] == WEIGHTS,
        "incompatible model/protocol",
    )
    n = meta["prefix_tokens"]
    require(type(n) is int and 0 < n <= 128, "prefix bound")
    require(0 < target.stat().st_size <= 8_000_000 and target.stat().st_size == meta["bytes"], "state size mismatch")
    require(sha(target) == meta["state_sha256"], "state digest mismatch")
    tensors = load_file(str(target), device="cpu")
    count, heads = model.config.n_layer, model.config.n_head
    dim = model.config.n_embd // heads
    require(set(tensors) == {f"{i}.{k}" for i in range(count) for k in ("k", "v")}, "tensor names mismatch")
    for t in tensors.values():
        require(
            tuple(t.shape) == (1, heads, n, dim) and t.dtype == torch.float32 and bool(torch.isfinite(t).all()),
            "tensor contract mismatch",
        )
    return meta, tuple((tensors[f"{i}.k"], tensors[f"{i}.v"]) for i in range(count))


def consume(root, suffix):
    from safetensors.torch import save_file
    from transformers import DynamicCache

    torch, tok, model = load(root)
    meta, layers = validate(root, torch, model)
    require(meta["producer_pid"] != os.getpid(), "producer/consumer must be distinct processes")
    ids = tok(suffix, return_tensors="pt", add_special_tokens=False).input_ids
    n = meta["prefix_tokens"]
    mask = torch.ones((1, n + ids.shape[1]), dtype=torch.long)
    positions = torch.arange(n, n + ids.shape[1])
    start = time.perf_counter()
    with torch.inference_mode():
        restored = model(
            input_ids=ids,
            past_key_values=DynamicCache.from_legacy_cache(layers),
            attention_mask=mask,
            cache_position=positions,
            use_cache=True,
        ).logits
        # Same shape/position but no actual prefix information.
        zeros = tuple(tuple(torch.zeros_like(t) for t in pair) for pair in layers)
        ablated = model(
            input_ids=ids,
            past_key_values=DynamicCache.from_legacy_cache(zeros),
            attention_mask=mask,
            cache_position=positions,
            use_cache=True,
        ).logits
        suffix_only = model(input_ids=ids, use_cache=False).logits
    save_file(
        {"restored": restored.contiguous(), "ablated": ablated.contiguous(), "suffix_only": suffix_only.contiguous()},
        str(root / "receiver.safetensors"),
    )
    write_json(
        root / "receiver.json", {"receiver_pid": os.getpid(), "seconds_including_controls": time.perf_counter() - start}
    )
    # Negative checks: reject incompatible metadata and corrupted bytes.
    for key, value in (("revision", "wrong"), ("state_sha256", "0" * 64), ("prefix_tokens", 0)):
        bad = dict(meta)
        bad[key] = value
        write_json(root / "manifest.json", bad)
        try:
            validate(root, torch, model)
        except RuntimeError:
            pass
        else:
            raise RuntimeError("negative check unexpectedly accepted " + key)
        finally:
            write_json(root / "manifest.json", meta)


def baseline(root, case):
    from safetensors.torch import save_file

    torch, tok, model = load(root)
    prefix, suffix = CASES[case]
    p = tok(prefix, return_tensors="pt", add_special_tokens=False).input_ids
    s = tok(suffix, return_tensors="pt", add_special_tokens=False).input_ids
    with torch.inference_mode():
        full = model(input_ids=torch.cat((p, s), dim=1), use_cache=False).logits[:, -s.shape[1] :, :]
    save_file({"full": full.contiguous()}, str(root / "baseline.safetensors"))


def run(report):
    import torch
    import transformers
    from safetensors.torch import load_file

    rows = []
    with tempfile.TemporaryDirectory(prefix="orqevia-kv-") as tmp:
        root = Path(tmp)
        prepare(root)
        env = dict(
            os.environ,
            HF_HUB_OFFLINE="1",
            TRANSFORMERS_OFFLINE="1",
            HF_HUB_DISABLE_TELEMETRY="1",
            TOKENIZERS_PARALLELISM="false",
        )
        for case, (prefix, suffix) in CASES.items():
            for mode, arg in (("produce", case), ("consume", suffix), ("baseline", case)):
                subprocess.run(
                    [sys.executable, str(Path(__file__).resolve()), mode, str(root), arg],
                    check=True,
                    env=env,
                    timeout=180,
                )
            reference = load_file(str(root / "baseline.safetensors"))["full"]
            outputs = load_file(str(root / "receiver.safetensors"))
            meta = read_json(root / "manifest.json")
            actual = outputs["restored"]
            require(bool(torch.isfinite(actual).all()), "nonfinite logits")
            delta = float((reference - actual).abs().max())
            ablation = float((reference - outputs["ablated"]).abs().max())
            suffix_delta = float((reference - outputs["suffix_only"]).abs().max())
            top1 = bool(torch.equal(reference.argmax(-1), actual.argmax(-1)))
            rows.append(
                {
                    "repository_label": case,
                    "max_abs_logit_error": delta,
                    "all_suffix_top1_equal": top1,
                    "zero_cache_error": ablation,
                    "suffix_only_error": suffix_delta,
                    "state_bytes": meta["bytes"],
                    "prefix_utf8_bytes": len(prefix.encode()),
                    "prefix_tokens": meta["prefix_tokens"],
                    "negative_metadata_checks": 3,
                    "passed": delta <= 0.001 and top1 and ablation > 0.01 and suffix_delta > 0.01,
                }
            )
    result = {
        "protocol": PROTOCOL,
        "model": MODEL,
        "revision": REV,
        "weights_sha256": WEIGHTS,
        "torch": torch.__version__,
        "transformers": transformers.__version__,
        "scope": "distinct local processes; fictional domain fixtures; not authenticated transport or repo mesh",
        "cases": rows,
        "passed": all(row["passed"] for row in rows),
    }
    write_json(report, result)
    print(json.dumps(result, indent=2))
    require(result["passed"], "qualification failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["run", "produce", "consume", "baseline"])
    parser.add_argument("path", type=Path)
    parser.add_argument("argument", nargs="?")
    args = parser.parse_args()
    if args.mode == "run":
        run(args.path)
    else:
        {"produce": produce, "consume": consume, "baseline": baseline}[args.mode](args.path, args.argument)
