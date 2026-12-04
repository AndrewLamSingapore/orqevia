"""Trust Fabric v1 synthetic reference. Not a production authorization engine."""

import hashlib
import json
import re
from datetime import datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

DOMAIN = "orqevia.trust-fabric.receipt.v1"
PRODUCTS = {"maxwell", "velyqua", "portal", "genesis", "living-worlds"}
SCOPE = "synthetic-read-only"
CLASSIFICATION = "SYNTHETIC_ONLY"


def canonical(fields):
    return json.dumps(fields, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def token(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,79}", value) is not None


def hex_value(value, size):
    return isinstance(value, str) and re.fullmatch(rf"[a-f0-9]{{{size}}}", value) is not None


def utc(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError("strict UTC timestamp required")
    return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def valid_fields(fields):
    if not isinstance(fields, list) or len(fields) != 13:
        return False
    if not all(isinstance(value, str) for value in fields):
        return False
    return (
        fields[0] == DOMAIN
        and fields[1] in PRODUCTS
        and all(token(fields[i]) for i in (2, 3, 4, 5))
        and fields[6] == SCOPE
        and fields[7] == CLASSIFICATION
        and hex_value(fields[8], 40)
        and hex_value(fields[11], 64)
        and hex_value(fields[12], 64)
    )


def verify(record, artifact, pins, grants, now):
    """Verify against caller-controlled synthetic policy snapshots; never grant execution."""
    try:
        if not isinstance(record, dict) or set(record) != {"fields", "signature"}:
            return "INVALID"
        fields, signature = record["fields"], record["signature"]
        if not valid_fields(fields) or not hex_value(signature, 128):
            return "INVALID"
        if not isinstance(artifact, bytes) or len(artifact) > 65536:
            return "INVALID"
        issued, expires, observed = utc(fields[9]), utc(fields[10]), utc(now)
        if not issued <= observed < expires or (expires - issued).total_seconds() > 300:
            return "INVALID"
        if hashlib.sha256(artifact).hexdigest() != fields[12]:
            return "INVALID"
        # Policy is supplied independently of the receipt. Missing context is not valid.
        if not isinstance(pins, dict) or not isinstance(grants, dict):
            return "UNKNOWN"
        pin = pins.get((fields[3], fields[4]))
        grant = grants.get(fields[5])
        if pin is None or grant is None:
            return "UNKNOWN"
        if (
            not isinstance(pin, dict)
            or set(pin) != {"key", "not_before", "not_after", "revoked"}
            or not hex_value(pin["key"], 64)
            or pin["revoked"] is not False
        ):
            return "INVALID"
        if not utc(pin["not_before"]) <= issued <= observed < utc(pin["not_after"]):
            return "INVALID"
        if expires > utc(pin["not_after"]):
            return "INVALID"
        if not isinstance(grant, dict) or set(grant) != {
            "product",
            "issuer",
            "key_id",
            "action",
            "scope",
            "request_sha256",
            "expires",
            "revoked",
        }:
            return "INVALID"
        expected = {
            "product": fields[1],
            "issuer": fields[3],
            "key_id": fields[4],
            "action": fields[2],
            "scope": fields[6],
            "request_sha256": fields[11],
            "expires": grant["expires"],
            "revoked": False,
        }
        if grant != expected or grant["revoked"] is not False or not observed < utc(grant["expires"]):
            return "INVALID"
        if expires > utc(grant["expires"]):
            return "INVALID"
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(pin["key"])).verify(
            bytes.fromhex(signature), canonical(fields)
        )
        return "VALID"
    except (ValueError, TypeError, KeyError, InvalidSignature, OverflowError):
        return "INVALID"


def verify_wire(wire, artifact, pins, grants, now):
    """Verify the bounded canonical ASCII envelope; no network or execution authority."""
    if not isinstance(wire, bytes) or not 1 <= len(wire) <= 2048:
        return "INVALID"
    try:
        record = json.loads(wire.decode("ascii"))
        if not isinstance(record, dict) or set(record) != {"fields", "signature"}:
            return "INVALID"
        if not valid_fields(record["fields"]) or not hex_value(record["signature"], 128):
            return "INVALID"
        # Byte equality rejects duplicate keys, alternate encodings and whitespace.
        expected = canonical({"fields": record["fields"], "signature": record["signature"]})
        if wire != expected:
            return "INVALID"
        return verify(record, artifact, pins, grants, now)
    except (ValueError, TypeError, KeyError, RecursionError):
        return "INVALID"
