"""Cross-language test harness with disposable synthetic keys, no serialized private key."""

import hashlib
import json
import subprocess
from copy import deepcopy
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.trust_fabric_v1 import DOMAIN, PRODUCTS, canonical, verify, verify_wire


def main():
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    artifact = b"synthetic cross-language result"
    request = hashlib.sha256(b"synthetic request").hexdigest()
    now = "2026-12-04T00:01:00Z"
    fields = [
        DOMAIN,
        "maxwell",
        "action-001",
        "demo-issuer",
        "demo-key",
        "demo-grant",
        "synthetic-read-only",
        "SYNTHETIC_ONLY",
        "a" * 40,
        "2026-12-04T00:00:00Z",
        "2026-12-04T00:05:00Z",
        request,
        hashlib.sha256(artifact).hexdigest(),
    ]
    pins = {
        ("demo-issuer", "demo-key"): {
            "key": public,
            "not_before": "2026-12-04T00:00:00Z",
            "not_after": "2026-12-04T01:00:00Z",
            "revoked": False,
        }
    }
    grants = {
        "demo-grant": {
            "product": "maxwell",
            "issuer": "demo-issuer",
            "key_id": "demo-key",
            "action": "action-001",
            "scope": "synthetic-read-only",
            "request_sha256": request,
            "expires": "2026-12-04T00:05:00Z",
            "revoked": False,
        }
    }
    cases = []
    expected = []

    def signed(values):
        return {"fields": list(values), "signature": key.sign(canonical(values)).hex()}

    def case(name, verdict, record, payload=artifact, pinset=pins, grantset=grants, clock=now):
        observed = verify(record, payload, pinset, grantset, clock)
        if observed != verdict:
            raise AssertionError(f"{name}: Python {observed}, expected {verdict}")
        wire_pins = None if pinset is None else {":".join(k): v for k, v in pinset.items()}
        cases.append(
            deepcopy(
                {
                    "name": name,
                    "record": record,
                    "artifact": payload.hex(),
                    "pins": wire_pins,
                    "grants": grantset,
                    "now": clock,
                }
            )
        )
        expected.append(verdict)

    for product in sorted(PRODUCTS):
        values = list(fields)
        values[1] = product
        policy = deepcopy(grants)
        policy["demo-grant"]["product"] = product
        case(product, "VALID", signed(values), grantset=policy)

    record = signed(fields)
    for index in range(13):
        altered = deepcopy(record)
        altered["fields"][index] = "changed"
        case(f"tampered field {index}", "UNKNOWN" if index in (3, 4, 5) else "INVALID", altered)
    case("unknown key", "UNKNOWN", record, pinset={})
    case("unknown grant", "UNKNOWN", record, grantset={})
    case("missing policy", "UNKNOWN", record, pinset=None)
    case("modified bytes", "INVALID", record, payload=artifact + b"!")
    case("expired", "INVALID", record, clock=fields[10])
    case("before issue", "INVALID", record, clock="2026-12-03T23:59:59Z")
    case("invalid calendar", "INVALID", record, clock="2026-02-30T00:01:00Z")
    for name, field, value in [
        ("key revoked", "revoked", True),
        ("key expires", "not_after", "2026-12-04T00:04:00Z"),
        ("bad public key", "key", "0" * 64),
    ]:
        policy = deepcopy(pins)
        policy[("demo-issuer", "demo-key")][field] = value
        case(name, "INVALID", record, pinset=policy)
    for name, field, value in [
        ("grant revoked", "revoked", True),
        ("grant expires", "expires", "2026-12-04T00:04:00Z"),
        ("grant request mismatch", "request_sha256", "0" * 64),
        ("grant key mismatch", "key_id", "other"),
    ]:
        policy = deepcopy(grants)
        policy["demo-grant"][field] = value
        case(name, "INVALID", record, grantset=policy)
    for name, index, value in [
        ("signed production scope", 6, "production"),
        ("signed excessive lifetime", 10, "2026-12-04T00:06:00Z"),
        ("signed unicode token", 2, "action-\u00e9"),
    ]:
        altered = list(fields)
        altered[index] = value
        case(name, "INVALID", signed(altered))
    case("bad signature", "INVALID", {**record, "signature": "0" * 128})
    case("additional fields", "INVALID", {**record, "authority": "production"})


    # Canonical wire format is an additional boundary, not a migration of old receipts.
    wire = canonical(record)
    wire_cases = [
        ("canonical wire", wire, "VALID"),
        ("duplicate fields", b'{"fields":[],' + wire[1:], "INVALID"),
        ("duplicate signature", b'{"signature":"bad",' + wire[1:], "INVALID"),
        ("escaped duplicate key", b'{"fi' + bytes([92]) + b'u0065lds":[],' + wire[1:], "INVALID"),
        ("leading whitespace", b" " + wire, "INVALID"),
        ("trailing newline", wire + bytes([10]), "INVALID"),
        ("reordered keys", canonical({"signature": record["signature"], "fields": fields}), "INVALID"),
        ("extra key", canonical({**record, "extra": True}), "INVALID"),
        ("utf8 BOM", bytes.fromhex("efbbbf") + wire, "INVALID"),
        ("invalid byte", bytes([255]) + wire, "INVALID"),
        ("oversize", b" " * 2049, "INVALID"),
        ("deep nesting", b"[" * 1024 + b"]" * 1024, "INVALID"),
        ("empty wire", b"", "INVALID"),
        ("truncated wire", wire[:-1], "INVALID"),
        ("tampered canonical signature", canonical({**record, "signature": "0" * 128}), "INVALID"),
    ]
    for name, raw, verdict in wire_cases:
        observed = verify_wire(raw, artifact, pins, grants, now)
        if observed != verdict:
            raise AssertionError(f"{name}: Python {observed}, expected {verdict}")
        cases.append({"name": name, "wire": raw.hex(), "artifact": artifact.hex(),
                      "pins": {":".join(k): v for k, v in pins.items()}, "grants": grants, "now": now})
        expected.append(verdict)

    runner = Path(__file__).with_name("trust_fabric_v1_fixture_runner.mjs")
    output = subprocess.run(
        ["node", str(runner)], input=json.dumps(cases), text=True, capture_output=True, check=True, timeout=30
    )
    actual = json.loads(output.stdout)
    if actual != expected:
        raise AssertionError([(c["name"], e, a) for c, e, a in zip(cases, expected, actual, strict=True) if e != a])
    print(f"TRUST_FABRIC_CROSS_LANGUAGE {len(cases)}/{len(cases)}")


if __name__ == "__main__":
    main()
