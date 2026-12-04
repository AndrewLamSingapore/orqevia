"""Independently verify fixed synthetic Portal snapshot and its outer demo receipt."""

import hashlib
import json
import re
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

SCOPE = [
    "orqevia.portal.synthetic-receipt.v1",
    "fixed-research-snapshot-001",
    "SYNTHETIC_ONLY",
    "read-only-research-provenance",
    "192be83268dc72d6f686e3570e3d400fc2df0ec8",
]


def canonical(value):
    # This deliberately restricted ASCII fixture has no floats or non-ASCII keys.
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def expected_payload():
    artifact = {
        "id": "synthetic-portal-001",
        "title": "Synthetic research hypothesis",
        "evidence_level": "CONCEPTUAL-INFERENCE",
        "status": "EXPLORING",
        "provenance": "Invented offline fixture; no external observation.",
        "lifecycle": [{"evidence_basis": "AI-GENERATED-HYPOTHESIS"}],
    }
    snapshot = {
        "schema_version": "portal-artifact-snapshot-v1",
        "artifact_id": artifact["id"],
        "exported_at_utc": "2026-12-04T00:00:00.000Z",
        "export_mode": "LOCAL_USER_INITIATED",
        "qualification_status": "CONCEPTUAL-INFERENCE",
        "uncertainty_labels": ["CONCEPTUAL-INFERENCE", "EXPLORING", "AI-GENERATED-HYPOTHESIS"],
        "provenance": artifact["provenance"],
        "notice": (
            "This snapshot preserves the exact displayed artifact. Its digest detects byte-level semantic changes; "
            "it does not promote a claim or prove historical truth."
        ),
        "artifact": artifact,
    }
    snapshot["digest"] = {
        "algorithm": "SHA-256",
        "canonical_encoding": "portal-canonical-json-v1",
        "value": hashlib.sha256(canonical(snapshot)).hexdigest(),
    }
    return canonical(snapshot)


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

    check("original", verify(receipt, payload, key), True)
    check("changed artifact", verify(receipt, payload + b"!", key), False)
    changed = json.loads(payload)
    changed["qualification_status"] = "VERIFIED"
    check("qualification promotion", verify(receipt, canonical(changed), key), False)
    for index in range(6):
        fields = list(receipt["fields"])
        fields[index] = "changed"
        check(f"changed field {index}", verify({**receipt, "fields": fields}, payload, key), False)
    check("wrong key", verify(receipt, payload, "0" * 64), False)
    check("bad signature", verify({**receipt, "signature": "0" * 128}, payload, key), False)
    check("extra property", verify({**receipt, "authority": "production"}, payload, key), False)
    check("malformed signature", verify({**receipt, "signature": receipt["signature"] + "\n"}, payload, key), False)
    check("missing record", verify(None, payload, key), False)
    report = {"scope": "synthetic provenance only", "passed": len(cases), "total": len(cases), "results": cases}
    (root / "verification-report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("PORTAL_SYNTHETIC_INTEROP_SUMMARY", len(cases), "/", len(cases))


if __name__ == "__main__":
    main()
