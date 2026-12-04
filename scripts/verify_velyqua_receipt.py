"""Independent verifier for a fixed synthetic VELYQUA bench receipt, not water quality."""

import hashlib
import json
import re
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

SCOPE = [
    "orqevia.velyqua.synthetic-receipt.v1",
    "fixed-bench-frame-001",
    "SYNTHETIC_ONLY",
    "read-only-acquisition-integrity",
    "b676a77e46fb28f6af559175d2edd741ef6d9a08",
]


def canonical(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def crc16(data):
    crc = 65535
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0xA001 if crc & 1 else 0)
    return crc


def expected_payload():
    body = bytes([1, 3, 4, 0, 42, 1, 0])
    frame = body + crc16(body).to_bytes(2, "little")
    return canonical(
        [
            "velyqua.synthetic-acquisition.v1",
            frame.hex(),
            "42",
            "256",
            hashlib.sha256(frame).hexdigest(),
            str(len(frame)),
            "synthetic-capture-001",
            "synthetic-attempt-001",
            "synthetic-bench",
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
    except (ValueError, InvalidSignature):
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

    check("valid original", verify(receipt, payload, key), True)
    check("changed artifact", verify(receipt, payload + b"!", key), False)
    for index in range(6):
        fields = list(receipt["fields"])
        fields[index] = "changed"
        check(f"changed field {index}", verify({**receipt, "fields": fields}, payload, key), False)
    check("wrong key", verify(receipt, payload, "0" * 64), False)
    check("bad signature", verify({**receipt, "signature": "0" * 128}, payload, key), False)
    check("extra property", verify({**receipt, "authority": "production"}, payload, key), False)
    check("malformed signature", verify({**receipt, "signature": receipt["signature"] + "\n"}, payload, key), False)
    check("missing record", verify(None, payload, key), False)
    report = {"scope": "synthetic acquisition only", "passed": len(cases), "total": len(cases), "results": cases}
    (root / "verification-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("VELYQUA_SYNTHETIC_INTEROP_SUMMARY", len(cases), "/", len(cases))


if __name__ == "__main__":
    main()
