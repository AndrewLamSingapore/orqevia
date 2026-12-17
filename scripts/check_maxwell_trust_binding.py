"""Disposable signed outcome binding; no production keys or execution authority."""

import argparse
import hashlib
import json
import subprocess
from copy import deepcopy
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.trust_fabric_v1 import DOMAIN, canonical, verify_wire
from app.evidence_product import validate_receipt, canonical_bytes
from scripts.qualify_maxwell_cognitive_adapter import REVISION, qualify

ISSUED = "2026-12-17T00:00:00Z"
NOW = "2026-12-17T00:01:00Z"
EXPIRES = "2026-12-17T00:05:00Z"


def require(condition, label):
    if not condition:
        raise AssertionError(label)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    root = parser.parse_args().checkout
    keys = {name: Ed25519PrivateKey.generate() for name in ("old-key", "new-key")}
    pins = {
        ("fixture-issuer", name): {
            "key": key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex(),
            "not_before": ISSUED,
            "not_after": "2026-12-17T01:00:00Z",
            "revoked": False,
        }
        for name, key in keys.items()
    }
    grants = {}
    artifacts = []
    records = []
    for index, case in enumerate(((735, 14, 4, True), (200, 5, 3, False)), 1):
        cartons, skus, crew, special = case
        operation, size = ("unstuff", "40ft") if index == 1 else ("stuff", "20ft")
        request = {
            "cartons": cartons,
            "skus": skus,
            "crew": crew,
            "special_handling": special,
            "operation": operation,
            "container_size": size,
        }
        result = qualify(root, (case,), operation=operation, container_size=size)
        receipt = result["receipt"]
        require(validate_receipt(receipt)["verdict"] == "VALID", "Inner receipt invalid")
        require(receipt["envelope"]["verification"]["state"] == "PARTIAL", "Inner state overstated")
        require(result["execution_authorized"] is False, "Unexpected authority")
        artifact = canonical_bytes({"request": request, "qualification": result})
        action = f"maxwell-outcome-{index}"
        grant_id = f"grant-{index}"
        name = "old-key" if index == 1 else "new-key"
        # A separately supplied fixture policy, not a trust root from the artifact.
        grants[grant_id] = {
            "product": "maxwell",
            "issuer": "fixture-issuer",
            "key_id": name,
            "action": action,
            "scope": "synthetic-read-only",
            "request_sha256": digest(canonical_bytes(request)),
            "expires": EXPIRES,
            "revoked": False,
        }
        fields = [
            DOMAIN,
            "maxwell",
            action,
            "fixture-issuer",
            name,
            grant_id,
            "synthetic-read-only",
            "SYNTHETIC_ONLY",
            REVISION,
            ISSUED,
            EXPIRES,
            grants[grant_id]["request_sha256"],
            digest(artifact),
        ]
        record = {"fields": fields, "signature": keys[name].sign(canonical(fields)).hex()}
        artifacts.append(artifact)
        records.append(record)

    cases, expected = [], []

    def check(label, record, artifact, verdict, pinset=pins, grantset=grants, clock=NOW):
        wire = canonical(record)
        require(verify_wire(wire, artifact, pinset, grantset, clock) == verdict, label)
        cases.append(
            deepcopy(
                {
                    "name": label,
                    "wire": wire.hex(),
                    "artifact": artifact.hex(),
                    "pins": {":".join(k): v for k, v in pinset.items()},
                    "grants": grantset,
                    "now": clock,
                }
            )
        )
        expected.append(verdict)

    first, second = records
    a, b = artifacts
    check("first actual computed outcome", first, a, "VALID")
    check("second actual computed outcome", second, b, "VALID")
    check("repeat verification is read-only", first, a, "VALID")
    check("substituted outcome", first, b, "INVALID")
    check("modified outcome", first, a + b" ", "INVALID")
    check("unknown issuer key", first, a, "UNKNOWN", pinset={})
    check("unknown grant", first, a, "UNKNOWN", grantset={})
    check("expired receipt", first, a, "INVALID", clock=EXPIRES)
    revoked = deepcopy(pins)
    revoked[("fixture-issuer", "old-key")]["revoked"] = True
    check("revoked old key", first, a, "INVALID", pinset=revoked)
    check("separate active key remains valid", second, b, "VALID", pinset=revoked)
    bad_grants = deepcopy(grants)
    bad_grants["grant-1"]["request_sha256"] = grants["grant-2"]["request_sha256"]
    check("request substitution", first, a, "INVALID", grantset=bad_grants)
    bad_grants = deepcopy(grants)
    bad_grants["grant-1"]["revoked"] = True
    check("revoked grant", first, a, "INVALID", grantset=bad_grants)
    altered = deepcopy(first)
    altered["fields"][8] = "0" * 40
    check("modified source revision", altered, a, "INVALID")
    forged = deepcopy(first)
    forged["signature"] = keys["new-key"].sign(canonical(first["fields"])).hex()
    check("wrong signer", forged, a, "INVALID")

    runner = Path(__file__).with_name("trust_fabric_v1_fixture_runner.mjs")
    output = subprocess.run(
        ["node", str(runner)], input=json.dumps(cases), text=True, capture_output=True, check=True, timeout=30
    )
    require(json.loads(output.stdout) == expected, "Node verifier disagrees")
    print(
        json.dumps(
            {
                "scope": "SYNTHETIC_MAXWELL_SIGNED_OUTCOME_BINDING",
                "maxwell_revision": REVISION,
                "computed_outcomes": 2,
                "python_node_cases": len(cases),
                "all_expected": True,
                "inner_receipt_verification": "PARTIAL",
                "signatures": "DISPOSABLE_ED25519",
                "external_issuer_trust": False,
                "execution_authorized": False,
                "production": False,
                "commercial_acceptance": False,
            }
        )
    )


if __name__ == "__main__":
    main()
