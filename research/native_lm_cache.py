"""Pretrained same-checkpoint KV-cache handoff, fictional prompts only."""

import hashlib
import json
import tempfile
from pathlib import Path

import torch
from huggingface_hub import snapshot_download
from safetensors.torch import load_file, save_file
from transformers import AutoModelForCausalLM, AutoTokenizer, DynamicCache

MODEL = "HuggingFaceTB/SmolLM2-135M-Instruct"
REV = "1aa2c784701448c41116d0470738b551c29a99d2"
WEIGHT_SHA = "5af571cbf074e6d21a03528d2330792e532ca608f24ac70a143f6b369968ab8c"
PROMPTS = (
    "The fictional warehouse contains red boxes. The box color is",
    "The fictional aquarium has a blue label. The label color is",
    "The fictional study uses a control group. The study uses",
    "The fictional game character carries a lantern. The character carries",
)


def model(path):
    return AutoModelForCausalLM.from_pretrained(
        path,
        local_files_only=True,
        trust_remote_code=False,
        use_safetensors=True,
        torch_dtype=torch.float32,
        attn_implementation="eager",
    ).eval()


def main():
    torch.set_num_threads(2)
    torch.manual_seed(123)
    path = Path(
        snapshot_download(
            MODEL,
            revision=REV,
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
        if hashlib.file_digest(handle, "sha256").hexdigest() != WEIGHT_SHA:
            raise ValueError("weight digest mismatch")
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, trust_remote_code=False)
    sender, receiver = model(path), model(path)
    rows = []
    with tempfile.TemporaryDirectory() as folder, torch.inference_mode():
        for index, prompt in enumerate(PROMPTS):
            ids = tokenizer(prompt, return_tensors="pt").input_ids
            prefix, suffix = ids[:, :-1], ids[:, -1:]
            baseline = receiver(ids, use_cache=False).logits[:, -1, :]
            cache = sender(prefix, use_cache=True).past_key_values
            legacy = cache.to_legacy_cache()
            tensors = {}
            for layer, (key, value) in enumerate(legacy):
                tensors[f"k{layer}"] = key.contiguous()
                tensors[f"v{layer}"] = value.contiguous()
            wire = Path(folder) / f"fixture-{index}.safetensors"
            save_file(tensors, str(wire))
            if wire.stat().st_size > 16 * 1024 * 1024:
                raise ValueError("cache fixture exceeds bound")
            received = load_file(str(wire), device="cpu")
            if set(received) != set(tensors):
                raise ValueError("cache key mismatch")
            for name, value in received.items():
                if value.shape != tensors[name].shape or value.dtype != torch.float32:
                    raise ValueError("cache layout mismatch")
                if not torch.isfinite(value).all():
                    raise ValueError("nonfinite cache")
            restored = DynamicCache.from_legacy_cache(
                tuple((received[f"k{i}"], received[f"v{i}"]) for i in range(len(legacy)))
            )
            transferred = receiver(suffix, past_key_values=restored, use_cache=True).logits[:, -1, :]
            zero = DynamicCache.from_legacy_cache(
                tuple((torch.zeros_like(key), torch.zeros_like(value)) for key, value in legacy)
            )
            control = receiver(suffix, past_key_values=zero, use_cache=True).logits[:, -1, :]
            diff = (baseline - transferred).abs().max().item()
            control_diff = (baseline - control).abs().max().item()
            same_top = bool(baseline.argmax(-1).eq(transferred.argmax(-1)).all())
            if not same_top or diff > 0.005 or control_diff <= 0.005:
                raise AssertionError((index, same_top, diff, control_diff))
            rows.append(
                {
                    "fixture": index,
                    "prefix_tokens": prefix.numel(),
                    "cache_file_bytes": wire.stat().st_size,
                    "max_logit_error": diff,
                    "zero_cache_max_logit_error": control_diff,
                    "same_top_token": same_top,
                }
            )
    print(
        json.dumps(
            {
                "model": MODEL,
                "revision": REV,
                "weight_sha256": WEIGHT_SHA,
                "scope": "two same-checkpoint model instances; serialized KV cache; one CPU process",
                "production_qualified": False,
                "cross_model_qualified": False,
                "rows": rows,
            }
        )
    )


if __name__ == "__main__":
    main()
