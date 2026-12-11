"""Native KV cache serialization/equivalence; no heterogeneous mapping claim."""

import hashlib
import importlib.util
import json
import struct
from pathlib import Path

import torch
from transformers import DynamicCache

spec = importlib.util.spec_from_file_location("bridge_v1", Path(__file__).with_name("heterogeneous_lm_bridge.py"))
if spec is None or spec.loader is None:
    raise RuntimeError("missing frozen model loader")
v1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v1)

MAX_HEADER = 4096
MAX_SEQUENCE = 256
MAX_PAYLOAD = 64 * 1024 * 1024
PROMPTS = (
    ("The fictional lantern is blue.", " Its color is"),
    ("A basket contains seven apples.", " The count is"),
    ("The square is above the circle.", " The circle is"),
    ("Water temperature increased slowly.", " The trend is"),
)


def shape_for(config, length):
    if type(length) is not int or not 1 <= length <= MAX_SEQUENCE:
        raise ValueError("invalid sequence length")
    heads = getattr(config, "num_key_value_heads", config.num_attention_heads)
    width = getattr(config, "head_dim", None) or config.hidden_size // config.num_attention_heads
    return (1, heads, length, width)


def identity(config, model_spec):
    name, revision, digest = model_spec
    return {"model": name, "revision": revision, "weights_sha256": digest, "architecture": config.model_type}


def pack(cache, config, model_spec, length):
    layers = cache.to_legacy_cache() if hasattr(cache, "to_legacy_cache") else cache
    shape = shape_for(config, length)
    if len(layers) != config.num_hidden_layers:
        raise ValueError("invalid layer count")
    parts = []
    for pair in layers:
        if len(pair) != 2:
            raise ValueError("invalid key/value pair")
        for tensor in pair:
            if tensor.shape != shape or tensor.dtype != torch.float32 or not torch.isfinite(tensor).all():
                raise ValueError("invalid cache tensor")
            parts.append(tensor.detach().cpu().contiguous().numpy().astype("<f4", copy=False).tobytes())
    payload = b"".join(parts)
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("cache exceeds byte limit")
    header = {
        "version": 1,
        "identity": identity(config, model_spec),
        "length": length,
        "dtype": "float32-le",
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
    }
    encoded = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("ascii")
    if len(encoded) > MAX_HEADER:
        raise ValueError("header exceeds byte limit")
    return struct.pack("<I", len(encoded)) + encoded + payload


def unpack(packet, config, model_spec):
    if len(packet) < 4 or len(packet) > 4 + MAX_HEADER + MAX_PAYLOAD:
        raise ValueError("invalid packet size")
    size = struct.unpack_from("<I", packet)[0]
    if not 1 <= size <= MAX_HEADER or 4 + size > len(packet):
        raise ValueError("invalid header size")
    try:
        header = json.loads(packet[4 : 4 + size])
    except (UnicodeError, ValueError) as exc:
        raise ValueError("invalid header") from exc
    if not isinstance(header, dict) or set(header) != {
        "version",
        "identity",
        "length",
        "dtype",
        "payload_sha256",
    }:
        raise ValueError("invalid header schema")
    if type(header["version"]) is not int or header["version"] != 1 or header["dtype"] != "float32-le":
        raise ValueError("unsupported cache format")
    if header["identity"] != identity(config, model_spec):
        raise ValueError("model identity mismatch")
    shape = shape_for(config, header["length"])
    block_size = 4 * shape[0] * shape[1] * shape[2] * shape[3]
    payload = packet[4 + size :]
    if len(payload) != block_size * 2 * config.num_hidden_layers or len(payload) > MAX_PAYLOAD:
        raise ValueError("invalid cache payload length")
    if hashlib.sha256(payload).hexdigest() != header["payload_sha256"]:
        raise ValueError("cache integrity mismatch")
    layers = []
    for i in range(config.num_hidden_layers):
        pair = []
        for j in range(2):
            offset = (i * 2 + j) * block_size
            tensor = torch.frombuffer(bytearray(payload[offset : offset + block_size]), dtype=torch.float32)
            tensor = tensor.reshape(shape)
            if not torch.isfinite(tensor).all():
                raise ValueError("nonfinite cache values")
            pair.append(tensor)
        layers.append(tuple(pair))
    if config.model_type == "llama":
        return DynamicCache.from_legacy_cache(tuple(layers))
    if config.model_type == "gpt2":
        return tuple(layers)
    raise ValueError("unsupported architecture")


def rejected(packet, config, model_spec):
    try:
        unpack(packet, config, model_spec)
    except ValueError:
        return True
    return False


def evaluate(model_tuple, other_tuple, model_spec, other_spec):
    model, tokenizer, _ = model_tuple
    other, _, _ = other_tuple
    records = []
    for prefix, suffix in PROMPTS:
        prefix_ids = tokenizer(prefix, return_tensors="pt", add_special_tokens=False).input_ids
        suffix_ids = tokenizer(suffix, return_tensors="pt", add_special_tokens=False).input_ids
        length = prefix_ids.shape[1]
        prefill = model(prefix_ids, use_cache=True)
        packet = pack(prefill.past_key_values, model.config, model_spec, length)
        restored = unpack(packet, model.config, model_spec)
        native = model(torch.cat((prefix_ids, suffix_ids), dim=1), use_cache=False).logits[:, length:, :]
        cached = model(suffix_ids, past_key_values=restored, use_cache=True).logits
        max_error = float((native - cached).abs().max())
        equivalent = bool(torch.allclose(native, cached, atol=0.001, rtol=0.001))
        top1_equal = bool(native.argmax(-1).eq(cached.argmax(-1)).all())
        modified = packet[:-1] + bytes([packet[-1] ^ 1])
        records.append(
            {
                "prefix_tokens": length,
                "continuation_tokens": suffix_ids.shape[1],
                "wire_bytes": len(packet),
                "max_abs_logit_error": max_error,
                "logits_equivalent": equivalent,
                "all_top1_equal": top1_equal,
                "foreign_model_rejected": rejected(packet, other.config, other_spec),
                "wrong_revision_rejected": rejected(
                    packet, model.config, (model_spec[0], "wrong-revision", model_spec[2])
                ),
                "truncated_rejected": rejected(packet[:-1], model.config, model_spec),
                "corrupt_rejected": rejected(modified, model.config, model_spec),
            }
        )
    gate = all(
        row[key]
        for row in records
        for key in (
            "logits_equivalent",
            "all_top1_equal",
            "foreign_model_rejected",
            "wrong_revision_rejected",
            "truncated_rejected",
            "corrupt_rejected",
        )
    )
    return {"identity": identity(model.config, model_spec), "native_cache_gate": gate, "records": records}


def main():
    torch.set_num_threads(2)
    with torch.inference_mode():
        models = [v1.load(model) for model in v1.MODELS]
        results = [
            evaluate(models[a], models[b], v1.MODELS[a], v1.MODELS[b])
            for a, b in ((0, 1), (1, 0))
        ]
    passed = all(result["native_cache_gate"] for result in results)
    print(
        json.dumps(
            {
                "scope": "same-model native KV serialization and continuation; foreign identity rejection",
                "security_scope": "local integrity digest only; no authentication or transport security",
                "heterogeneous_cache_transfer": False,
                "production_qualified": False,
                "all_native_cache_gates": passed,
                "results": results,
            },
            sort_keys=True,
        )
    )
    if not passed:
        raise SystemExit("native cache qualification failed")


if __name__ == "__main__":
    main()
