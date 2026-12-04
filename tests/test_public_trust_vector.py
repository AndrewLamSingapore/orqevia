"""Public synthetic-only reference vector; no production signing or runtime import."""

import hashlib
import json
import re

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUBLIC_KEY = "d9a57094396423101ecd7c0f4778af3c6ce7c41a9c251f21bcf195a32c3d9d75"
SIGNATURE = "ad6b345c5fb030351c7bea909c077d80e2428ed060a049d82c133aebf0448b0ffae34fe2b34df5161ae7c78ce6db37311658f207a69fe2377a3a56df518dae01"
ARTIFACT = "Synthetic workload review: 12 tasks, 3 flagged for manual review."
FIELDS = (
    "orqevia.demo.receipt.v1",
    "synthetic-demo-001",
    "demo-issuer-v1",
    "SYNTHETIC_ONLY",
    "2026-12-04T00:00:00Z",
    "eb00f375d5df3d8b4dd720e4065df2716b4e01c32933e75ae41be7dfa37ad39d",
)


def verify(fields, signature, artifact):
    """Independent Python verifier for fixed synthetic vector only."""
    if not isinstance(fields, (list, tuple)) or len(fields) != 6:
        return "INVALID"
    if not all(isinstance(field, str) for field in fields):
        return "INVALID"
    if (
        fields[0] != FIELDS[0]
        or not re.fullmatch(r"[a-z0-9-]{1,64}", fields[1])
        or tuple(fields[2:5]) != FIELDS[2:5]
        or not re.fullmatch(r"[a-f0-9]{64}", fields[5])
        or not isinstance(signature, str)
        or not re.fullmatch(r"[a-f0-9]{128}", signature)
        or not isinstance(artifact, str)
    ):
        return "INVALID"
    try:
        artifact_bytes = artifact.encode("utf-8")
    except UnicodeEncodeError:
        return "INVALID"
    if len(artifact_bytes) > 4096:
        return "INVALID"
    if hashlib.sha256(artifact_bytes).hexdigest() != fields[5]:
        return "INVALID"
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY)).verify(
            bytes.fromhex(signature),
            json.dumps(fields, separators=(",", ":"), ensure_ascii=True).encode("ascii"),
        )
    except InvalidSignature:
        return "INVALID"
    return "VALID"


def test_synthetic_public_lab_vector():
    assert verify(FIELDS, SIGNATURE, ARTIFACT) == "VALID"


@pytest.mark.parametrize(
    "index,value",
    [(0, "v2"), (1, "other"), (2, "unknown"), (3, "PRODUCTION"), (4, "2027-01-01T00:00:00Z"), (5, "0" * 64)],
)
def test_tampered_fields(index, value):
    fields = list(FIELDS)
    fields[index] = value
    assert verify(fields, SIGNATURE, ARTIFACT) == "INVALID"


def test_tampered_artifact_signature_and_malformed_inputs():
    assert verify(FIELDS, SIGNATURE, ARTIFACT + "!") == "INVALID"
    assert verify(FIELDS, "0" * 128, ARTIFACT) == "INVALID"
    assert verify(FIELDS + ("extra",), SIGNATURE, ARTIFACT) == "INVALID"
    assert verify(FIELDS, SIGNATURE + "\n", ARTIFACT) == "INVALID"
    assert verify(FIELDS, SIGNATURE, "x" * 4097) == "INVALID"
