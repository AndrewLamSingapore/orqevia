"""Compositional two-attribute communication; unseen pairs and distractor stress."""

import copy
import importlib.util
import json
import struct
from pathlib import Path

import torch
from torch import nn

spec = importlib.util.spec_from_file_location(
    "numeric", Path(__file__).with_name("heterogeneous_lm_count_extraction.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing extraction utilities")
numeric = importlib.util.module_from_spec(spec)
spec.loader.exec_module(numeric)
diag, v3, v1 = numeric.diag, numeric.v3, numeric.v1
WORDS = (v3.TASKS[0][1], numeric.WORDS)
TRAIN = ("sandal", "muffin", "coaster", "notepad")
VAL = ("saucer", "badge")
TEST = ("spatula", "sponge", "wrench")
TRAIN_PATTERNS = (
    "The stock has {number} {color} {obj} units.",
    "Recorded {obj}: color {color}, quantity {number}.",
)
VAL_PATTERNS = ("There are {number} items of type {obj}, all {color}.",)
TEST_PATTERNS = (
    "The {obj} comes in {color}; there are {number} pieces.",
    "Quantity {number}, shade {color}, item {obj}.",
)
FEATURES = ("input_mean", "early_mean", "middle_mean", "middle_last", "input_middle_mean")


def fixtures(objects, patterns, seen):
    return [
        (pattern.format(obj=obj, color=WORDS[0][c], number=WORDS[1][n]), (c, n))
        for pattern in patterns
        for obj in objects
        for c in range(8)
        for n in range(8)
        if ((c + n) % 2 == 0) == seen
    ]


def distractors():
    rows = []
    for c in range(8):
        for n in range(8):
            if (c + n) % 2 == 0:
                continue
            target = f"{WORDS[1][n]} {WORDS[0][c]} spatula units"
            other = f"{WORDS[1][(n + 2) % 8]} {WORDS[0][(c + 2) % 8]} sponge units"
            rows.append((f"Stock: {target}; {other}. Report the spatula.", (c, n)))
            rows.append((f"Stock: {other}; {target}. Report the spatula.", (c, n)))
    return rows


def features(model, examples):
    return numeric.extract(model, [(prompt, 0) for prompt, _ in examples])


def labels(examples):
    return torch.tensor([pair for _, pair in examples])


def quantize(rows):
    restored = []
    for row in rows:
        values = (row * 255).round().clamp(0, 255).to(torch.uint8).flatten().tolist()
        packet = struct.pack("<16B", *values)
        weights = torch.tensor(list(packet), dtype=rows.dtype).reshape(2, 8)
        restored.append(weights / weights.sum(-1, keepdim=True).clamp_min(1))
    return torch.stack(restored)


def lexical_control(examples, binding=False):
    result = []
    for prompt, _ in examples:
        text = prompt
        if binding:
            text = next((part for part in prompt.split(";") if "spatula units" in part), "")
            text = text.split(". Report")[0]
        tokens = text.lower().replace(",", " ").replace(".", " ").replace(";", " ").split()
        found = [[i for i, word in enumerate(words) if word in tokens] for words in WORDS]
        result.append([items[0] if len(items) == 1 else -1 for items in found])
    return torch.tensor(result)


def evaluate(sender, receiver, train, validation, test, stress):
    train_y, val_y = labels(train), labels(validation)
    with torch.no_grad():
        train_x, val_x = features(sender, train), features(sender, validation)
        probes, selected = [], []
        for task in range(2):
            options = []
            for feature in FEATURES:
                for penalty in (0.001, 0.01, 0.1):
                    probe = diag.fit(train_x[feature], train_y[:, task], 8, penalty)
                    score = int(probe(val_x[feature]).argmax(-1).eq(val_y[:, task]).sum())
                    options.append((score, feature, penalty, probe))
            score, feature, penalty, probe = max(options, key=lambda row: row[0])
            val_scores = probe(val_x[feature])
            temp = min(
                (1.0, 4.0, 8.0, 16.0),
                key=lambda t: float(nn.functional.cross_entropy(val_scores * t, val_y[:, task])),
            )
            probes.append((feature, probe, temp))
            selected.append({"feature": feature, "penalty": penalty, "temperature": temp, "validation_correct": score})

        def posterior(data):
            return torch.stack([(probe(data[feature]) * temp).softmax(-1) for feature, probe, temp in probes], 1)

        train_p, val_p = posterior(train_x), posterior(val_x)
        train_q, val_q = quantize(train_p), quantize(val_p)
        model, tokenizer, _ = receiver
        model.eval()
        model.requires_grad_(False)
        embedding = model.get_input_embeddings()
        ids = [v3.candidate_ids(tokenizer, words) for words in WORDS]
        initial = torch.stack([embedding(i).detach().clone() for i in ids])
        scale = initial.square().mean().sqrt().clamp_min(1e-8)

        def embed(text):
            return embedding(torch.tensor(tokenizer.encode(text, add_special_tokens=False), dtype=torch.long))[None]

        prefix, separator = embed("The object is"), embed(" and the quantity is")
        suffixes = (embed(". Its color is"), embed(". Its count is"))

    torch.manual_seed(20261212)
    residual = nn.Parameter(torch.zeros_like(initial))
    optimizer = torch.optim.AdamW([residual], lr=0.03, weight_decay=0.01)

    def codebook():
        return initial + scale * residual

    def soft_vectors(p, code):
        return torch.einsum("btk,tkd->btd", p, code)

    def hard_vectors(y, code):
        return torch.stack((code[0, y[:, 0]], code[1, y[:, 1]]), dim=1)

    def logits(vectors, task):
        n = len(vectors)
        inputs = torch.cat(
            (
                prefix.expand(n, -1, -1),
                vectors[:, 0:1],
                separator.expand(n, -1, -1),
                vectors[:, 1:2],
                suffixes[task].expand(n, -1, -1),
            ),
            dim=1,
        )
        out = model(inputs_embeds=inputs, use_cache=False).logits[:, -1, ids[task]]
        if not torch.isfinite(out).all():
            raise ValueError("nonfinite receiver logits")
        return out

    @torch.no_grad()
    def decode(vectors):
        return torch.stack(
            [torch.cat([logits(chunk, task).argmax(-1) for chunk in vectors.split(16)]) for task in range(2)],
            dim=1,
        )

    def loss(vectors, target):
        return sum(nn.functional.cross_entropy(logits(vectors, t), target[:, t]) for t in range(2)) / 2

    @torch.no_grad()
    def score():
        code = codebook()
        return min(
            int(decode(soft_vectors(p, code)).eq(val_y).all(-1).sum()) for p in (val_p, val_q)
        )

    best = copy.deepcopy(residual.detach())
    best_score, selected_step = score(), 0
    for step in range(1, 81):
        idx = torch.randperm(len(train_y))[:8]
        optimizer.zero_grad()
        code = codebook()
        p = train_q[idx] if step % 2 else train_p[idx]
        objective = (
            loss(soft_vectors(p, code), train_y[idx]) + loss(hard_vectors(train_y[idx], code), train_y[idx])
        ) / 2
        objective = objective + 0.01 * residual.square().mean()
        objective.backward()
        nn.utils.clip_grad_norm_([residual], 1.0, error_if_nonfinite=True)
        optimizer.step()
        if step % 20 == 0:
            current = score()
            if current > best_score:
                best, best_score, selected_step = copy.deepcopy(residual.detach()), current, step

    @torch.no_grad()
    def report(examples, binding):
        y = labels(examples)
        p = posterior(features(sender, examples))
        q = quantize(p)
        code = codebook()
        hard = p.argmax(-1)
        decoded = torch.tensor([struct.unpack("2B", struct.pack("2B", *row.tolist())) for row in hard])
        methods = {
            "sender": hard,
            "learned_hard": decode(hard_vectors(decoded, code)),
            "learned_soft": decode(soft_vectors(p, code)),
            "learned_uint8": decode(soft_vectors(q, code)),
            "gold_oracle": decode(hard_vectors(y, code)),
            "shuffled": decode(soft_vectors(q.roll(1, 0), code)),
            "mean": decode(soft_vectors(q.mean(0).expand_as(q), code)),
            "lexical_template_control": lexical_control(examples, binding),
        }
        results = {}
        for name, prediction in methods.items():
            correct = prediction.eq(y)
            results[name] = {
                "color": int(correct[:, 0].sum()),
                "count": int(correct[:, 1].sum()),
                "joint": int(correct.all(-1).sum()),
            }
        n = len(y)
        gate = (
            results["learned_uint8"]["joint"] / n >= 0.75
            and results["learned_uint8"]["joint"] > max(results[k]["joint"] for k in ("shuffled", "mean"))
            and results["learned_uint8"]["joint"] >= results["learned_soft"]["joint"] - int(0.02 * n)
        )
        return {"cases": n, "results": results, "joint_soft_gate": gate}

    with torch.no_grad():
        residual.copy_(best)
        clean = report(test, False)
        stress_result = report(stress, True)
    return {
        "sender": sender[0].config.model_type,
        "receiver": model.config.model_type,
        "selection": selected,
        "selected_step": selected_step,
        "validation_worst_joint_correct": best_score,
        "hard_payload_bytes": 2,
        "soft_payload_bytes": 16,
        "receiver_codebook_parameters": residual.numel(),
        "heldout_pairs": clean,
        "distractor_stress": stress_result,
    }


def main():
    torch.set_num_threads(2)
    torch.manual_seed(20261212)
    assert len(set(TRAIN + VAL + TEST)) == len(TRAIN + VAL + TEST)
    train = fixtures(TRAIN, TRAIN_PATTERNS, True)
    validation = fixtures(VAL, VAL_PATTERNS, True)
    test = fixtures(TEST, TEST_PATTERNS, False)
    stress = distractors()
    assert not {pair for _, pair in train}.intersection(pair for _, pair in test + stress)
    assert {pair for _, pair in validation} <= {pair for _, pair in train}
    models = [v1.load(model) for model in v1.MODELS]
    results = [
        evaluate(models[a], models[b], train, validation, test, stress) for a, b in ((0, 1), (1, 0))
    ]
    print(
        json.dumps(
            {
                "scope": "two supervised attribute heads with withheld combinations; not arbitrary latent transfer",
                "payload_scope": "local bytes only, shared vocabularies and framing excluded",
                "train_cases": len(train),
                "validation_cases": len(validation),
                "production_qualified": False,
                "results": results,
                "all_joint_gates": all(row["heldout_pairs"]["joint_soft_gate"] for row in results),
                "all_stress_gates": all(row["distractor_stress"]["joint_soft_gate"] for row in results),
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
