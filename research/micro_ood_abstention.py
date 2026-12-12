"""Stress-test a frozen compact classifier on previously unseen cue words and malformed clauses."""

import importlib.util
import json
import re
from pathlib import Path

POS = ("authorized", "endorsed", "ratified", "validated")
NEG = ("disallowed", "refused", "vetoed", "prohibited")
NEUTRAL = ("observed", "documented", "reported", "described")


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    if spec is None or spec.loader is None:
        raise RuntimeError("missing research module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fixtures(base):
    rows = []
    for i, (positive, negative, neutral) in enumerate(zip(POS, NEG, NEUTRAL, strict=True)):
        for j, (left, right) in enumerate(zip(base.COLORS, base.COUNTS, strict=True)):
            for text, role in (
                (f"{left} is {positive}", 0),
                (f"status for {right} is {negative}", 1),
                (f"the entry {left} was not {negative}", 0),
                (f"the status is not {positive} for {right}", 1),
                (f"{neutral} is the status of {left}", 2),
            ):
                rows.append(("unseen_cue", text, role, i, j))
    missing_labels = (
        "the entry was selected",
        "the item was approved",
        "the choice was accepted",
        "the record was confirmed",
        "the entry was rejected",
        "the item was excluded",
        "the choice was discarded",
        "the record was denied",
    )
    for left, right, missing in zip(base.COLORS, base.COUNTS, missing_labels, strict=True):
        for text in (
            f"{left} is not not approved",
            f"{left} and {right} are confirmed",
            f"{left} is approved and rejected",
            missing,
            f"{left} approved rejected",
            f"{left} is not selected but approved",
            f"{left} is approved?",
            f"{left} is approved because the other choice was rejected",
        ):
            rows.append(("malformed_or_outside_grammar", text, 2, -1, -1))
    for left, right in zip(base.COLORS, base.COUNTS, strict=True):
        for text, role in (
            (f"{left} is approved", 0),
            (f"status for {right} is not rejected", 0),
            (f"{left} is rejected", 1),
            (f"the status is not approved for {right}", 1),
            (f"the entry {left} was noted", 2),
        ):
            rows.append(("known_control", text, role, -1, -1))
    assert len({text for _, text, _, _, _ in rows}) == len(rows)
    return rows


def compile_guard(base):
    # Compile the fixed admitted grammar once per research run, not per clause.
    # No OOD synonyms are added; the guard does not select a role.
    labels = "|".join(map(re.escape, base.COLORS + base.COUNTS))
    cues = "|".join(map(re.escape, base.POSITIVE + base.NEGATIVE + base.NEUTRAL))
    cue = rf"(?:currently |explicitly |formally )?(?:not )?(?:{cues})"
    patterns = tuple(
        re.compile(re.escape(wrapper).replace(r"\{label\}", rf"(?:{labels})").replace(r"\{cue\}", cue))
        for wrapper in base.WRAPPERS
    )

    def admitted(text):
        return isinstance(text, str) and len(text) <= 256 and any(pattern.fullmatch(text) for pattern in patterns)

    return admitted


def guarded(base, predict, text):
    """Compatibility helper for a single clause; bulk callers reuse compile_guard."""
    return predict(text) if compile_guard(base)(text) else 2


def score(rows, predict):
    result = {}
    for family, text, gold, _, _ in rows:
        entry = result.setdefault(
            family,
            {"cases": 0, "correct": 0, "answered": 0, "wrong_answered": 0, "unsupported_answered": 0},
        )
        predicted = predict(text)
        entry["cases"] += 1
        entry["correct"] += int(predicted == gold)
        entry["answered"] += int(predicted != 2)
        entry["wrong_answered"] += int(predicted != 2 and predicted != gold)
        entry["unsupported_answered"] += int(family != "known_control" and predicted != 2)
    return result


def main():
    import torch

    base = load("baseline", "micro_compositional_abstention.py")
    torch.set_num_threads(2)
    train, validation, test = (base.fixture(split) for split in ("train", "validation", "test"))
    vocab = {word: i for i, word in enumerate(sorted({w for text, _ in train for w in base.tokens(text)}))}
    assert not set(POS + NEG + NEUTRAL).intersection(vocab)
    rows = fixtures(base)
    admitted = compile_guard(base)
    # Independent grammar oracle: enumerate the finite admitted vocabulary.
    # Compare the compiled recognizer to exact membership for the existing
    # in-domain, held-out and malformed fixtures before training.
    admitted_clauses = {
        wrapper.format(label=label, cue=prefix + negation + cue)
        for wrapper in base.WRAPPERS
        for label in base.COLORS + base.COUNTS
        for prefix in ("", "currently ", "explicitly ", "formally ")
        for negation in ("", "not ")
        for cue in base.POSITIVE + base.NEGATIVE + base.NEUTRAL
    }
    probes = {text for text, _ in train + validation + test}
    probes.update(text for _, text, _, _, _ in rows)
    probes.update(admitted_clauses)
    assert all(admitted(text) == (text in admitted_clauses) for text in probes)
    assert not admitted(None) and not admitted("x" * 257)
    reports = []
    for seed in base.SEEDS:
        captured = {}

        def export(model, threshold):
            def predict(text):
                with torch.inference_mode():
                    confidence, label = model(base.encode(text, vocab)).softmax(-1).max(0)
                    return int(label) if float(confidence) >= threshold else 2

            captured["raw"] = score(rows, predict)
            captured["guarded"] = score(rows, lambda text: predict(text) if admitted(text) else 2)

        original = base.train_one(4, seed, vocab, train, validation, base.scenes(test, 901), export=export)
        assert original["qualified"]
        reports.append(dict(captured, seed=seed))
    control = score(rows, base.rule)
    guarded_control = score(rows, lambda text: base.rule(text) if admitted(text) else 2)
    assert all(r["guarded"]["known_control"]["correct"] == 40 for r in reports)
    assert all(
        r["guarded"][family]["unsupported_answered"] == 0
        for r in reports
        for family in ("unseen_cue", "malformed_or_outside_grammar")
    )
    print(
        json.dumps(
            {
                "scope": "frozen recipe; unseen cue vocabulary, malformed clauses and known controls",
                "production_qualified": False,
                "ood_cases": len(rows) - 40,
                "known_cases": 40,
                "reports": reports,
                "deterministic": control,
                "guarded_deterministic": guarded_control,
                "all_guarded_abstention_gates": True,
                "grammar_oracle_cases": len(probes),
                "limitations": "synthetic authored examples; unseen synonyms have semantic labels but are outside admitted grammar; no independent blind test",
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
