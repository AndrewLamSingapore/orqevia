"""Third-architecture numeric communication qualification with pinned Qwen weights."""

import importlib.util
import json
from pathlib import Path

import torch

spec = importlib.util.spec_from_file_location(
    "numeric_bridge", Path(__file__).with_name("heterogeneous_lm_numeric_end_to_end.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing numeric bridge")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)
v1, count, v3 = bridge.v1, bridge.count, bridge.v3
QWEN = (
    "Qwen/Qwen2.5-0.5B-Instruct",
    "c89bee90d9f811437d9735454613c35b4a3c4dc8",
    "fdf756fa7fcbe7404d5c60e26bff1a0c8b8aa1f72ced49e7dd0210fe288fb7fe",
)
VALIDATION = ("sleeve", "goblet", "tassel", "cable")
TEST = ("gauge", "valve", "nozzle", "handle", "pendant", "buckle pin")
VAL_PATTERNS = (
    "The allocation for {obj} is {number} units. Quantity:",
    "A receipt shows {number} pieces of {obj}. Count:",
)
TEST_PATTERNS = (
    "There are {number} individual pieces of {obj} in the lot. Total:",
    "For item {obj}, the recorded count is {number}. Quantity:",
    "The storage ledger lists {number} units of {obj}. Count:",
    "The batch contains exactly {number} instances of {obj}. Number:",
)


def main():
    torch.set_num_threads(2)
    prior = set(count.TRAIN_OBJECTS + count.VAL_OBJECTS + count.TEST_OBJECTS + bridge.VALIDATION + bridge.TEST)
    prior |= set(v3.TRAIN) | set(v3.TEST) | set(v1.TRAIN_OBJECTS) | set(v1.TEST_OBJECTS)
    assert not prior.intersection(VALIDATION + TEST)
    assert len(set(VALIDATION + TEST)) == len(VALIDATION + TEST)
    old_templates = count.TRAIN_PATTERNS + count.VAL_PATTERNS + count.TEST_PATTERNS
    old_templates += bridge.VAL_PATTERNS + bridge.TEST_PATTERNS
    assert not set(old_templates).intersection(VAL_PATTERNS + TEST_PATTERNS)
    # Reuse the earlier numeric evaluator's reporting boundaries, with fresh fixtures.
    bridge.TEST = TEST
    bridge.TEST_PATTERNS = TEST_PATTERNS
    train = count.examples(count.TRAIN_OBJECTS, count.TRAIN_PATTERNS)
    validation = count.examples(VALIDATION, VAL_PATTERNS)
    test = count.examples(TEST, TEST_PATTERNS)
    specs = (*v1.MODELS, QWEN)
    models = [v1.load(item) for item in specs]
    assert [model[0].config.model_type for model in models] == ["llama", "gpt2", "qwen2"]
    task = v3.TASKS[1]
    results = []
    for a, b in ((0, 2), (2, 0), (1, 2), (2, 1)):
        result = bridge.evaluate(models[a], models[b], 1, task, train, validation, test)
        result["sender_model"] = specs[a][0]
        result["receiver_model"] = specs[b][0]
        results.append(result)
    print(
        json.dumps(
            {
                "scope": "three-architecture research; four Qwen-involving directed explicit-number codebook tests",
                "models": specs,
                "qwen_declared_license": "Apache-2.0",
                "license_scope": "publisher declaration only; complete rights/dependency review separate",
                "payload_scope": "local label/posterior bytes; shared codebook, vocabulary and framing excluded",
                "production_qualified": False,
                "train_cases_per_direction": len(train),
                "validation_cases_per_direction": len(validation),
                "results": results,
                "all_qwen_hard_gates": all(row["hard_label_gate"] and row["hard_family_gate"] for row in results),
                "all_qwen_soft_gates": all(
                    row["soft_label_gate"] and row["soft_family_gate"] and row["soft_retention_gate"]
                    for row in results
                ),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
