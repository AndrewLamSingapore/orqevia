"""Frozen native output readout for contextual contrast pairs, without learned probes."""

import importlib.util
import json
import re
from pathlib import Path

import torch

spec = importlib.util.spec_from_file_location(
    "polarity", Path(__file__).with_name("heterogeneous_lm_contextual_polarity.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing contextual benchmark")
polarity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(polarity)
v1, WORDS = polarity.v1, polarity.WORDS
VAL = ("tensioner", "grommet ring")
TEST = (("crossbar", "arbor"), ("trunnion", "stator"))
VAL_PATTERN = "The {obj} has actual shade {color}, rejected shade {other_color}, actual quantity {number}, rejected quantity {other_number}."
PATTERNS = (
    "For the {obj}, {other_color} was rejected in favor of {color}, and {number} units were accepted instead of {other_number}.",
    "The confirmed color of the {obj} is {color}, not {other_color}. The proposed count {other_number} is wrong; the actual count is {number}.",
)
QUERIES = (
    (
        ("\nThe actual color is", "\nThe actual quantity is"),
        ("\nConfirmed shade:", "\nConfirmed count:"),
        ("\nAnswer with the actual color:", "\nAnswer with the actual number of units:"),
    )
)


def native_scores(model_tuple, text, suffix, words):
    model, tokenizer, _ = model_tuple
    prompt = text + suffix
    prefix = tokenizer.encode(prompt, add_special_tokens=False)
    candidates = [tokenizer.encode(prompt + " " + word, add_special_tokens=False) for word in words]
    if any(seq[:len(prefix)] != prefix or len(seq) <= len(prefix) for seq in candidates):
        raise ValueError("unstable candidate tokenization")
    if all(len(seq) == len(prefix) + 1 for seq in candidates):
        ids = torch.tensor([prefix])
        logits = model(ids, use_cache=False).logits[0, -1].log_softmax(-1)
        return torch.stack([logits[seq[-1]] for seq in candidates])
    scores = []
    for seq in candidates:
        logits = model(torch.tensor([seq[:-1]]), use_cache=False).logits[0].log_softmax(-1)
        target = torch.tensor(seq[len(prefix):])
        score = logits[len(prefix)-1:len(seq)-1].gather(-1, target[:, None]).sum()
        scores.append(score)
    return torch.stack(scores)


def predict(model, rows, task, suffix):
    return [
        int(native_scores(model, text, suffix, WORDS[task]).argmax())
        for text, _ in rows
    ]


def position_control(text, last):
    result = []
    for words in WORDS:
        hits = [
            (match.start(), i)
            for i, word in enumerate(words)
            for match in re.finditer(r"\b" + re.escape(word) + r"\b", text.lower())
        ]
        if len(hits) != 2:
            raise ValueError("expected two explicit labels")
        result.append(sorted(hits)[int(last)][1])
    return result


def evaluate(model, validation, families):
    selected = []
    for task in range(2):
        choices = []
        for prompts in QUERIES:
            suffix = prompts[task]
            predictions = predict(model, validation, task, suffix)
            score = sum(int(p == gold[task]) for p, (_, gold) in zip(predictions, validation, strict=True))
            choices.append((score, suffix))
        selected.append(max(choices, key=lambda item: item[0]))
    results = []
    for pattern, rows in families:
        y = torch.tensor([pair for _, pair in rows])
        native = torch.tensor(
            [predict(model, rows, task, selected[task][1]) for task in range(2)]
        ).T
        methods = {
            "native": native,
            "first_mention": torch.tensor([position_control(text, False) for text, _ in rows]),
            "last_mention": torch.tensor([position_control(text, True) for text, _ in rows]),
            "grammar_control": torch.tensor([polarity.lexical(text, pattern) for text, _ in rows]),
        }
        # Also compare each mixed first/last shortcut; do not mistake order for understanding.
        methods["first_color_last_count"] = torch.stack(
            (methods["first_mention"][:, 0], methods["last_mention"][:, 1]), dim=1
        )
        methods["last_color_first_count"] = torch.stack(
            (methods["last_mention"][:, 0], methods["first_mention"][:, 1]), dim=1
        )
        reports = {}
        for name, pred in methods.items():
            correct = pred.eq(y)
            joint = correct.all(-1)
            reports[name] = {
                "joint": int(joint.sum()),
                "color": int(correct[:, 0].sum()),
                "count": int(correct[:, 1].sum()),
                "both_contrasts": int(joint.reshape(-1, 2).all(-1).sum()),
            }
        results.append({"cases": len(rows), "contrast_pairs": len(rows)//2, "methods": reports})
    # Each family has reversed attribute order. A single fixed positional strategy cannot solve both.
    total = sum(row["cases"] for row in results)
    pair_total = total // 2
    totals = {
        name: sum(row["methods"][name]["both_contrasts"] for row in results)
        for name in results[0]["methods"]
    }
    gate = all(
        row["methods"]["native"]["joint"] / row["cases"] >= 0.75
        and row["methods"]["native"]["both_contrasts"] / row["contrast_pairs"] >= 0.75
        for row in results
    ) and totals["native"] > max(
        totals[name] for name in ("first_mention", "last_mention", "first_color_last_count", "last_color_first_count")
    )
    return {
        "architecture": model[0].config.model_type,
        "selected": [{"validation_correct": score, "suffix": suffix} for score, suffix in selected],
        "families": results,
        "total_pairs": pair_total,
        "paired_totals": totals,
        "native_context_gate": gate,
    }


def main():
    torch.set_num_threads(2)
    names = VAL + TEST[0] + TEST[1]
    assert not set(names).intersection(polarity.TRAIN + polarity.VAL + polarity.TEST[0] + polarity.TEST[1])
    validation = polarity.examples(VAL, (VAL_PATTERN,), True, (2, 4))
    families = [
        (pattern, polarity.examples(objects, (pattern,), False, offset))
        for objects, pattern, offset in zip(TEST, PATTERNS, ((2, 6), (6, 2)), strict=True)
    ]
    with torch.inference_mode():
        results = [evaluate(v1.load(item), validation, families) for item in v1.MODELS]
    print(
        json.dumps(
            {
                "scope": "frozen next-token or sequence likelihood on authored contextual contrasts",
                "limitations": "fixed eight-label candidate vocabulary, validation prompt selection, no free-form decoding or receiver transfer",
                "models": v1.MODELS,
                "validation_cases": len(validation),
                "production_qualified": False,
                "results": results,
                "all_native_context_gates": all(row["native_context_gate"] for row in results),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
