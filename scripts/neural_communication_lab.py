"""Offline toy neural-state transfer experiment; not an LLM or runtime adapter."""

from __future__ import annotations

import json
import math
import random
import struct
from hashlib import sha256
from time import perf_counter_ns

SEED = 20261211
HOLDOUT = (3, 7, 11, 15, 19, 23, 27, 31)
WIRE = struct.Struct("<2f")


def sigmoid(x):
    return 1.0 / (1.0 + math.exp(-max(-60.0, min(60.0, x))))


def scale(x):
    if type(x) is not int or not 1 <= x <= 32:
        raise ValueError("synthetic input outside 1..32")
    return (x - 16.5) / 16.0


def encode(q, p):
    x = scale(q)
    return WIRE.pack(math.tanh(p[0] * x + p[1]), math.tanh(p[2] * x + p[3]))


def decode(payload, capacity, p):
    if type(payload) is not bytes or len(payload) != WIRE.size:
        raise ValueError("invalid latent payload length/type")
    a, b = WIRE.unpack(payload)
    if not all(math.isfinite(v) and abs(v) <= 1.0 for v in (a, b)):
        raise ValueError("invalid latent payload value")
    return sigmoid(p[4] * a + p[5] * b + p[6] * scale(capacity) + p[7])


def train(seed=SEED):
    rng = random.Random(seed)
    p = [rng.uniform(-0.5, 0.5) for _ in range(8)]
    rows = [(q, c) for q in range(1, 33) for c in range(1, 33) if c not in HOLDOUT]
    for _ in range(100):
        rng.shuffle(rows)
        for q, c in rows:
            x, z = scale(q), scale(c)
            a, b = math.tanh(p[0] * x + p[1]), math.tanh(p[2] * x + p[3])
            d = sigmoid(p[4] * a + p[5] * b + p[6] * z + p[7]) - int(q <= c)
            da, db = d * p[4] * (1 - a * a), d * p[5] * (1 - b * b)
            grad = (da * x, da, db * x, db, d * a, d * b, d * z, d)
            p = [v - 0.04 * g for v, g in zip(p, grad)]
    return p


def run(seed=SEED):
    p = train(seed)
    cases = [(q, c) for c in HOLDOUT for q in range(1, 33)]
    rng = random.Random(seed + 1)
    totals = {
        k: {"correct": 0, "bytes": 0, "receiver_ns": 0}
        for k in ("no_message", "text", "json", "latent", "counterfactual", "zero", "random")
    }
    for q, c in cases:
        answer = q <= c
        other = rng.randint(c + 1, 32) if answer else rng.randint(1, c)
        payloads = {
            "no_message": b"",
            "text": str(q).encode("ascii"),
            "json": json.dumps({"quantity": q}, separators=(",", ":")).encode("ascii"),
            "latent": encode(q, p),
            "counterfactual": encode(other, p),
            "zero": WIRE.pack(0, 0),
            "random": WIRE.pack(rng.uniform(-1, 1), rng.uniform(-1, 1)),
        }
        for mode, payload in payloads.items():
            start = perf_counter_ns()
            if mode == "no_message":
                prediction = c >= 17
            elif mode == "text":
                prediction = int(payload) <= c
            elif mode == "json":
                prediction = json.loads(payload)["quantity"] <= c
            else:
                prediction = decode(payload, c, p) >= 0.5
            t = totals[mode]
            t["receiver_ns"] += perf_counter_ns() - start
            t["bytes"] += len(payload)
            t["correct"] += int(prediction == answer)
    return {
        "schema": "orqevia.neural-communication.toy.v1",
        "scope": "synthetic toy neural classifier; not LLM Neuralese",
        "seed": seed,
        "train_cases": 768,
        "holdout_cases": len(cases),
        "holdout_capacities": list(HOLDOUT),
        "model_sha256": sha256(struct.pack("<8d", *p)).hexdigest(),
        "metrics": totals,
        "execution_authorized": False,
        "external_model_invoked": False,
        "production_qualified": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
