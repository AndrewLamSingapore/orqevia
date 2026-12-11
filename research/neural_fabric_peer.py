"""Offline shared learned activation protocol, not LLM Neuralese.

Only fictional integer fixtures 1..32; no repository content, secrets,
network, production execution, or automatic decisions. Run this file to
check every incoming and outgoing ecosystem pair. The model is frozen
from ORQEVIA PR #666; exact binary baseline remains authoritative.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import struct

ROLES = (
    "orqevia",
    "the-portal",
    "velyqua",
    "living-worlds",
    "sky-tablet",
    "maxwell-operations-toolkit",
    "authority-engine",
    "velyqua-website",
    "AndrewLamSingapore",
    "lam-flask-portfolio",
)
PARAMS = (
    2.6303103712583717,
    -1.2984296228559729,
    -2.5507827054960766,
    -1.144745809239487,
    -7.322185663534862,
    8.050982921813485,
    16.067814418328272,
    0.5896947744609563,
)
MODEL = "3cdabe32ad4a299ca6ef9ed6247e4384739b3035058d0354ea713586157374ca"
SCHEMA = "orqevia.synthetic-latent.v1"
WIRE = struct.Struct("<2f")


def scale(value):
    if type(value) is not int or not 1 <= value <= 32:
        raise ValueError("fictional integer 1..32 required")
    return (value - 16.5) / 16.0


def send(quantity, target):
    if target not in ROLES or target == REPOSITORY:
        raise ValueError("unknown or identical peer")
    x = scale(quantity)
    a = math.tanh(PARAMS[0] * x + PARAMS[1])
    b = math.tanh(PARAMS[2] * x + PARAMS[3])
    return {
        "schema": SCHEMA,
        "model": MODEL,
        "source": REPOSITORY,
        "target": target,
        "activation": WIRE.pack(a, b).hex(),
    }


def receive(message, capacity):
    if type(message) is not dict or set(message) != {
        "schema",
        "model",
        "source",
        "target",
        "activation",
    }:
        raise ValueError("invalid envelope")
    if (
        message["schema"] != SCHEMA
        or message["model"] != MODEL
        or message["source"] not in ROLES
        or message["source"] == REPOSITORY
        or message["target"] != REPOSITORY
    ):
        raise ValueError("peer or model mismatch")
    data = message["activation"]
    if type(data) is not str or len(data) != 16:
        raise ValueError("invalid activation length")
    a, b = WIRE.unpack(bytes.fromhex(data))
    if not all(math.isfinite(v) and abs(v) <= 1.0 for v in (a, b)):
        raise ValueError("invalid activation")
    z = scale(capacity)
    return PARAMS[4] * a + PARAMS[5] * b + PARAMS[6] * z + PARAMS[7] >= 0


def self_test():
    if hashlib.sha256(struct.pack("<8d", *PARAMS)).hexdigest() != MODEL:
        raise AssertionError("model fingerprint mismatch")
    correct = total = 0
    for peer in ROLES:
        if peer == REPOSITORY:
            continue
        for q in range(1, 33):
            outgoing = send(q, peer)
            incoming = dict(outgoing, source=peer, target=REPOSITORY)
            for c in (3, 7, 11, 15, 19, 23, 27, 31):
                actual = receive(incoming, c)
                correct += int(actual == (q <= c))
                total += 1
        for invalid in (
            dict(incoming, model="wrong"),
            dict(incoming, target=peer),
            dict(incoming, activation="0000c07f00000000"),
            dict(incoming, activation="00"),
        ):
            try:
                receive(invalid, 16)
            except ValueError:
                pass
            else:
                raise AssertionError("invalid envelope accepted")
    if correct != 253 * (len(ROLES) - 1) or total != 256 * (len(ROLES) - 1):
        raise AssertionError("unexpected accuracy")
    return {
        "repository": REPOSITORY,
        "model": MODEL,
        "peers": len(ROLES) - 1,
        "correct": correct,
        "cases": total,
        "unique_cases": 256,
        "activation_bytes": 8,
        "binary_baseline_bytes": 1,
        "binary_baseline_correct": total,
        "scope": "local synthetic compatibility; not live cross-repo traffic",
        "production_qualified": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send", type=int)
    parser.add_argument("--target", choices=ROLES)
    parser.add_argument("--receive")
    parser.add_argument("--capacity", type=int)
    args = parser.parse_args()
    if args.send is not None and args.target and args.receive is None:
        result = send(args.send, args.target)
    elif args.receive is not None and args.capacity is not None and args.send is None:
        if len(args.receive) > 1024:
            parser.error("fixture exceeds limit")
        result = {
            "prediction": receive(json.loads(args.receive), args.capacity),
            "production_qualified": False,
        }
    elif all(v is None for v in vars(args).values()):
        result = self_test()
    else:
        parser.error("choose --send with --target or --receive with --capacity")
    print(json.dumps(result, sort_keys=True))


REPOSITORY = "orqevia"

if __name__ == "__main__":
    main()
