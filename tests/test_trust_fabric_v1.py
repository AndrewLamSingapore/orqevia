"""Reference acceptance tests, entirely synthetic and isolated."""

import hashlib
from copy import deepcopy

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from app.trust_fabric_v1 import DOMAIN, PRODUCTS, canonical, verify

NOW = "2026-12-04T00:01:00Z"
ARTIFACT = b"synthetic result"
REQUEST = hashlib.sha256(b"synthetic request").hexdigest()


@pytest.fixture
def fixture():
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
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
        REQUEST,
        hashlib.sha256(ARTIFACT).hexdigest(),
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
            "request_sha256": REQUEST,
            "expires": "2026-12-04T00:05:00Z",
            "revoked": False,
        }
    }
    return key, fields, pins, grants


def signed(key, fields):
    return {"fields": fields, "signature": key.sign(canonical(fields)).hex()}


def test_all_products(fixture):
    key, fields, pins, grants = fixture
    for product in PRODUCTS:
        fields[1] = product
        grants["demo-grant"]["product"] = product
        assert verify(signed(key, fields), ARTIFACT, pins, grants, NOW) == "VALID"


@pytest.mark.parametrize("index", range(13))
def test_tampered_fields(fixture, index):
    key, fields, pins, grants = fixture
    record = signed(key, fields)
    record["fields"] = list(fields)
    record["fields"][index] = "changed"
    assert verify(record, ARTIFACT, pins, grants, NOW) != "VALID"


def test_policy_boundaries(fixture):
    key, fields, pins, grants = fixture
    record = signed(key, fields)
    assert verify(record, ARTIFACT, {}, grants, NOW) == "UNKNOWN"
    assert verify(record, ARTIFACT, pins, {}, NOW) == "UNKNOWN"
    assert verify(record, ARTIFACT + b"!", pins, grants, NOW) == "INVALID"
    assert verify(record, ARTIFACT, pins, grants, fields[10]) == "INVALID"
    bad = deepcopy(pins)
    bad[("demo-issuer", "demo-key")]["revoked"] = True
    assert verify(record, ARTIFACT, bad, grants, NOW) == "INVALID"
    bad_grants = deepcopy(grants)
    bad_grants["demo-grant"]["revoked"] = True
    assert verify(record, ARTIFACT, pins, bad_grants, NOW) == "INVALID"
    changed = list(fields)
    changed[6] = "production"
    assert verify(signed(key, changed), ARTIFACT, pins, grants, NOW) == "INVALID"
    changed = list(fields)
    changed[11] = "0" * 64
    assert verify(signed(key, changed), ARTIFACT, pins, grants, NOW) == "INVALID"
    changed = list(fields)
    changed[2] = "another-action"
    assert verify(signed(key, changed), ARTIFACT, pins, grants, NOW) == "INVALID"
    wrong = Ed25519PrivateKey.generate()
    assert verify(signed(wrong, fields), ARTIFACT, pins, grants, NOW) == "INVALID"
