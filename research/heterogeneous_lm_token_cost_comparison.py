"""Measure explicit-attribute recognition costs against deterministic controls."""

import importlib.util
import json
import statistics
import struct
import time
from pathlib import Path

import torch
from torch.nn import functional as F

spec = importlib.util.spec_from_file_location(
    "tokens", Path(__file__).with_name("heterogeneous_lm_token_attributes.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing token benchmark")
tokens = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tokens)
retrieval, v1, WORDS = tokens.retrieval, tokens.v1, tokens.WORDS


def input_features(model_tuple, text):
    model, tokenizer, _ = model_tuple
    ids = tokenizer(text, return_tensors="pt", add_special_tokens=False).input_ids
    embedded = model.get_input_embeddings()(ids)
    if model.config.model_type == "gpt2":
        positions = torch.arange(ids.shape[1], device=ids.device)[None, :]
        embedded = model.transformer.drop(embedded + model.transformer.wpe(positions))
    elif model.config.model_type != "llama":
        raise ValueError("unqualified input-layer shortcut")
    return embedded[0]


def raw_vectors(model_tuple, text):
    model, tokenizer, _ = model_tuple
    ids = tokenizer(" " + text, return_tensors="pt", add_special_tokens=False).input_ids
    return {"raw": F.normalize(model.get_input_embeddings()(ids)[0], dim=-1)}


def train_probes(model, train):
    data = [tokens.token_features(model, text) for text, _ in train]
    probes = []
    for task in range(2):
        labels = [
            tokens.token_labels(text, offsets, task, pair[task])
            for (text, pair), (offsets, _) in zip(train, data, strict=True)
        ]
        probes.append(tokens.fit_tokens([features["input"] for _, features in data], labels, 0.001))
    return probes


def neural(model, probes, queries, shortcut):
    answer = []
    for name, candidates in queries:
        if shortcut:
            vectors = {text: raw_vectors(model, text) for text in [name, *candidates]}
        else:
            vectors = retrieval.retrieval_vectors(model, [name, *candidates])
        selected = candidates[retrieval.rankings(name, candidates, vectors, "raw")]
        features = input_features(model, selected) if shortcut else tokens.token_features(model, selected)[1]["input"]
        answer.append(tuple(int(probe(features).argmax()) for probe in probes))
    return answer


def deterministic(queries):
    import re

    answer = []
    for name, candidates in queries:
        matches = [text for text in candidates if re.search(r"\b" + re.escape(name) + r"\b", text)]
        answer.append(tokens.lexical(matches[0]) if len(matches) == 1 else (-1, -1))
    return answer


def roundtrip(rows, mode):
    restored, size = [], 0
    for color, count in rows:
        if not (0 <= color < 8 and 0 <= count < 8):
            raise ValueError("unrecognized attribute")
        if mode == "compact":
            packet = struct.pack("BB", color, count)
            restored.append(struct.unpack("BB", packet))
        else:
            packet = json.dumps(
                {"color": WORDS[0][color], "count": WORDS[1][count]}, separators=(",", ":")
            ).encode("ascii")
            parsed = json.loads(packet)
            restored.append((WORDS[0].index(parsed["color"]), WORDS[1].index(parsed["count"])))
        size += len(packet)
    return restored, size


def evaluate(model, train, validation, families):
    start = time.perf_counter()
    probes = train_probes(model, train)
    train_ms = (time.perf_counter() - start) * 1000
    validation_text = list(dict.fromkeys(text for scene in validation for _, text, _ in scene))
    max_error = 0.0
    for text in validation_text:
        original = tokens.token_features(model, text)[1]["input"]
        shortcut = input_features(model, text)
        max_error = max(max_error, float((original - shortcut).abs().max()))
        if not torch.equal(original, shortcut):
            raise AssertionError("input shortcut not bit-exact on validation")
    queries, gold = [], []
    # One presentation order per scene: no rotations counted as independent samples.
    for family in families:
        for scene in family:
            candidates = [text for _, text, _ in scene]
            for name, _, pair in scene:
                queries.append((name, candidates))
                gold.append(pair)
    methods = {
        "full_forward_compact": (lambda q: neural(model, probes, q, False), "compact"),
        "input_shortcut_compact": (lambda q: neural(model, probes, q, True), "compact"),
        "deterministic_compact": (deterministic, "compact"),
        "deterministic_json": (deterministic, "json"),
    }
    reports = {}
    for name, (method, codec) in methods.items():
        # Warm up without timing; all subsequent repetitions use identical queries.
        roundtrip(method(queries[:3]), codec)
        elapsed, counts, sizes = [], [], []
        for _ in range(3):
            start = time.perf_counter()
            predictions, size = roundtrip(method(queries), codec)
            elapsed.append((time.perf_counter() - start) * 1000)
            counts.append(sum(int(a == b) for a, b in zip(predictions, gold, strict=True)))
            sizes.append(size)
        reports[name] = {
            "correct_each_run": counts,
            "total_payload_bytes_each_run": sizes,
            "elapsed_ms_each_run": elapsed,
            "median_ms_per_query": statistics.median(elapsed) / len(queries),
        }
    full = reports["full_forward_compact"]
    shortcut = reports["input_shortcut_compact"]
    conventional = reports["deterministic_compact"]
    same_accuracy = full["correct_each_run"] == shortcut["correct_each_run"] == conventional["correct_each_run"]
    return {
        "architecture": model[0].config.model_type,
        "cases": len(queries),
        "training_ms": train_ms,
        "model_parameter_bytes": sum(p.numel() * p.element_size() for p in model[0].parameters()),
        "embedding_parameter_bytes": sum(p.numel() * p.element_size() for p in model[0].get_input_embeddings().parameters()),
        "validation_shortcut_max_abs_error": max_error,
        "methods": reports,
        "shortcut_accuracy_matches": same_accuracy,
        "shortcut_speedup_vs_full": full["median_ms_per_query"] / shortcut["median_ms_per_query"],
        "shortcut_speedup_vs_deterministic": conventional["median_ms_per_query"] / shortcut["median_ms_per_query"],
        "practical_advantage_gate": (
            same_accuracy
            and min(shortcut["correct_each_run"]) == len(queries)
            and shortcut["median_ms_per_query"] <= conventional["median_ms_per_query"]
            and shortcut["total_payload_bytes_each_run"] == conventional["total_payload_bytes_each_run"]
        ),
    }


def main():
    torch.set_num_threads(2)
    train = [
        (retrieval.clause(pattern, name, pair), pair)
        for name in tokens.TRAIN
        for pattern in tokens.TRAIN_PATTERNS
        for pair in retrieval.pairs(True)
    ]
    validation = retrieval.scenes(tokens.VAL, tokens.VAL_PATTERN, True, 51)
    families = [
        retrieval.scenes(names, pattern, False, 61 + i)
        for i, (names, pattern) in enumerate(zip(tokens.TEST, tokens.TEST_PATTERNS, strict=True))
    ]
    with torch.inference_mode():
        results = [evaluate(v1.load(item), train, validation, families) for item in v1.MODELS]
    print(
        json.dumps(
            {
                "scope": "repeat #707 fixtures for cost comparison, not fresh generalization evidence",
                "timing_scope": "warm local CPU extraction, routing and serialization; excludes loading, training, network, receiver inference",
                "payload_scope": "local two-byte label pair or compact JSON; no framing or shared-codebook cost",
                "models": v1.MODELS,
                "production_qualified": False,
                "results": results,
                "all_practical_advantage_gates": all(row["practical_advantage_gate"] for row in results),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
