"""Independently reconstruct a bounded synthetic simulation and verify its receipt."""

import hashlib
import json
import re
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

SCOPE = [
    "orqevia.living-worlds.synthetic-receipt.v1",
    "fixed-simulation-001",
    "SYNTHETIC_ONLY",
    "read-only-deterministic-simulation",
    "aaf25c87c81ae0b135aa0afdf089f037e53bef7b",
]


def canonical(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def expected_payload():
    seed = "synthetic-interop-001"
    state = int(hashlib.sha256((seed + ":baseline").encode("ascii")).hexdigest()[:8], 16)
    denominator = 2**32
    scale = 2**36
    outcomes = []
    for _ in range(16):
        total = 0
        for _ in range(6):
            state = (1664525 * state + 1013904223) % denominator
            total += state
        # baseline + drift + 2 * (sum of six uniform samples - 3)
        outcomes.append(5 * scale + 32 * total)
    ordered = sorted(outcomes)
    assert sum(outcomes) % 16 == 0
    metrics = [sum(outcomes) // 16, ordered[1], ordered[7], ordered[13], ordered[0], ordered[-1]]
    return canonical(
        [
            "living-worlds.synthetic-simulation.v1",
            seed,
            "16",
            "10",
            "2",
            "1",
            str(scale),
            *map(str, metrics),
            "E1",
            "false",
            "false",
        ]
    )


def verify(record, payload, key):
    if not isinstance(record, dict) or set(record) != {"fields", "signature"}:
        return False
    fields = record["fields"]
    signature = record["signature"]
    if not isinstance(fields, list) or len(fields) != 6 or fields[:5] != SCOPE:
        return False
    if not isinstance(signature, str) or not re.fullmatch(r"[0-9a-f]{128}", signature):
        return False
    if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{64}", key):
        return False
    if payload != expected_payload() or fields[5] != hashlib.sha256(payload).hexdigest():
        return False
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(bytes.fromhex(signature), canonical(fields))
    except (InvalidSignature, ValueError):
        return False
    return True


def main():
    root = Path(sys.argv[1])
    receipt = json.loads((root / "receipt.json").read_bytes())
    payload = (root / "artifact.json").read_bytes()
    key = (root / "demo-public-key.txt").read_text(encoding="ascii")
    cases = []

    def check(name, actual, expected):
        if actual != expected:
            raise AssertionError(name)
        cases.append({"name": name, "passed": True})

    check("original independent simulation reconstruction", verify(receipt, payload, key), True)
    check("changed artifact", verify(receipt, payload + b"!", key), False)
    for index, value in [(13, "E5"), (14, "true"), (15, "true")]:
        changed = json.loads(payload)
        changed[index] = value
        check(f"unsupported claim {index}", verify(receipt, canonical(changed), key), False)
    for index in range(6):
        fields = list(receipt["fields"])
        fields[index] = "changed"
        check(f"changed field {index}", verify({**receipt, "fields": fields}, payload, key), False)
    check("wrong key", verify(receipt, payload, "0" * 64), False)
    check("bad signature", verify({**receipt, "signature": "0" * 128}, payload, key), False)
    check("extra property", verify({**receipt, "authority": "production"}, payload, key), False)
    check("malformed signature", verify({**receipt, "signature": receipt["signature"] + "\n"}, payload, key), False)
    check("missing record", verify(None, payload, key), False)
    report = {"scope": "synthetic simulation only", "passed": len(cases), "total": len(cases), "results": cases}
    (root / "verification-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("LIVING_WORLDS_SYNTHETIC_INTEROP_SUMMARY", len(cases), "/", len(cases))


if __name__ == "__main__":
    main()
