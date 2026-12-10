"""Offline synthetic trust ingress qualification."""

import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.trust_fabric_knowledge import admit, initialize_ledger, request_bytes
from app.trust_fabric_v1 import canonical, verify_wire
from tests.test_trust_fabric_v1 import ARTIFACT, NOW, signed
from tests.test_trust_fabric_v1 import fixture as legacy_fixture

# Register the shared pytest fixture explicitly rather than shadowing an import.
fixture = legacy_fixture


def bound(fixture, request):
    key, fields, pins, grants = fixture
    fields[11] = hashlib.sha256(request).hexdigest()
    grants["demo-grant"]["request_sha256"] = fields[11]
    return canonical(signed(key, fields)), pins, grants


def test_replay_persists_after_reopen(fixture, tmp_path):
    request = request_bytes("maxwell", "a" * 64)
    wire, pins, grants = bound(fixture, request)
    path = tmp_path / "admissions.sqlite"
    with sqlite3.connect(path) as ledger:
        initialize_ledger(ledger)
        assert admit(wire, ARTIFACT, request, pins, grants, NOW, ledger) == "ACCEPTED"
    ledger.close()
    with sqlite3.connect(path) as ledger:
        assert admit(wire, ARTIFACT, request, pins, grants, NOW, ledger) == "REPLAY"
        assert verify_wire(wire, ARTIFACT, pins, grants, NOW) == "VALID"
    ledger.close()


@pytest.mark.parametrize("change", ["recipient", "source", "nonce", "artifact", "missing_grant", "revoked", "expired", "wire"])
def test_rejection_does_not_consume_nonce(fixture, change):
    request = request_bytes("maxwell", "a" * 64)
    wire, pins, grants = bound(fixture, request)
    artifact, observed = ARTIFACT, NOW
    supplied = request
    if change == "recipient":
        supplied = request.replace(b'"orqevia"', b'"portal"')
    elif change == "source":
        supplied = request.replace(b'"maxwell"', b'"velyqua"')
    elif change == "nonce":
        supplied = request_bytes("maxwell", "b" * 64)
    elif change == "artifact":
        artifact += b"!"
    elif change == "missing_grant":
        grants = {}
    elif change == "revoked":
        grants["demo-grant"]["revoked"] = True
    elif change == "expired":
        observed = "2026-12-04T00:05:00Z"
    else:
        wire += b" "
    with sqlite3.connect(":memory:") as ledger:
        initialize_ledger(ledger)
        assert admit(wire, artifact, supplied, pins, grants, observed, ledger) in {"INVALID", "UNKNOWN"}
        assert ledger.execute("SELECT COUNT(*) FROM synthetic_knowledge_admissions").fetchone()[0] == 0
    ledger.close()


def test_missing_ledger_fails_closed(fixture):
    request = request_bytes("maxwell", "a" * 64)
    wire, pins, grants = bound(fixture, request)
    with sqlite3.connect(":memory:") as ledger:
        assert admit(wire, ARTIFACT, request, pins, grants, NOW, ledger) == "LEDGER_UNAVAILABLE"
    ledger.close()


def test_concurrent_admission_is_atomic(fixture, tmp_path):
    request = request_bytes("maxwell", "a" * 64)
    wire, pins, grants = bound(fixture, request)
    path = tmp_path / "admissions.sqlite"
    with sqlite3.connect(path) as ledger:
        initialize_ledger(ledger)
    ledger.close()

    def attempt(_):
        with sqlite3.connect(path) as connection:
            result = admit(wire, ARTIFACT, request, pins, grants, NOW, connection)
        connection.close()
        return result

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(attempt, range(4)))
    assert sorted(outcomes) == ["ACCEPTED", "REPLAY", "REPLAY", "REPLAY"]


def test_unsupported_sky_tablet_stays_excluded():
    with pytest.raises(ValueError):
        request_bytes("sky-tablet", "a" * 64)


def test_all_legacy_domains_are_isolated(fixture):
    from copy import deepcopy

    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    from app.trust_fabric_v1 import PRODUCTS

    _, template, template_pins, template_grants = fixture
    records = {}
    pins, grants = {}, {}
    nonce = "c" * 64
    for domain in sorted(PRODUCTS):
        key = Ed25519PrivateKey.generate()
        fields = list(template)
        issuer, key_id, grant_id = domain + "-issuer", domain + "-key", domain + "-grant"
        request = request_bytes(domain, nonce)
        artifact = canonical(["synthetic-domain-artifact", domain])
        fields[1:6] = [domain, domain + "-action", issuer, key_id, grant_id]
        fields[11] = hashlib.sha256(request).hexdigest()
        fields[12] = hashlib.sha256(artifact).hexdigest()
        pin = deepcopy(template_pins[("demo-issuer", "demo-key")])
        pin["key"] = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
        pins[(issuer, key_id)] = pin
        grant = deepcopy(template_grants["demo-grant"])
        grant.update(product=domain, issuer=issuer, key_id=key_id,
                     action=fields[2], request_sha256=fields[11])
        grants[grant_id] = grant
        records[domain] = (canonical(signed(key, fields)), artifact, request)
    assert set(records) == {"maxwell", "velyqua", "portal", "genesis", "living-worlds"}
    with sqlite3.connect(":memory:") as ledger:
        initialize_ledger(ledger)
        for domain, (wire, artifact, request) in records.items():
            for other in records:
                if other != domain:
                    assert admit(wire, artifact, records[other][2], pins, grants, NOW, ledger) == "INVALID"
            bad_grants = deepcopy(grants)
            bad_grants[domain + "-grant"]["product"] = next(d for d in records if d != domain)
            assert admit(wire, artifact, request, pins, bad_grants, NOW, ledger) == "INVALID"
            assert admit(wire, artifact, request, pins, grants, NOW, ledger) == "ACCEPTED"
            assert admit(wire, artifact, request, pins, grants, NOW, ledger) == "REPLAY"
        assert ledger.execute("SELECT COUNT(*) FROM synthetic_knowledge_admissions").fetchone()[0] == 5
    ledger.close()


def test_ledger_capacity_never_evicts_replay_history(fixture, monkeypatch):
    from app import trust_fabric_knowledge

    monkeypatch.setattr(trust_fabric_knowledge, "MAX_ADMISSIONS", 1)
    first = request_bytes("maxwell", "a" * 64)
    second = request_bytes("maxwell", "b" * 64)
    with sqlite3.connect(":memory:") as ledger:
        initialize_ledger(ledger)
        wire, pins, grants = bound(fixture, first)
        assert admit(wire, ARTIFACT, first, pins, grants, NOW, ledger) == "ACCEPTED"
        second_wire, second_pins, second_grants = bound(fixture, second)
        assert admit(second_wire, ARTIFACT, second, second_pins, second_grants, NOW, ledger) == "LEDGER_FULL"
        first_wire, first_pins, first_grants = bound(fixture, first)
        assert admit(first_wire, ARTIFACT, first, first_pins, first_grants, NOW, ledger) == "REPLAY"
        assert ledger.execute("SELECT COUNT(*) FROM synthetic_knowledge_admissions").fetchone()[0] == 1
    ledger.close()


def test_caller_transaction_is_not_consumed(fixture):
    request = request_bytes("maxwell", "a" * 64)
    wire, pins, grants = bound(fixture, request)
    with sqlite3.connect(":memory:") as ledger:
        initialize_ledger(ledger)
        ledger.execute("BEGIN")
        assert admit(wire, ARTIFACT, request, pins, grants, NOW, ledger) == "LEDGER_UNAVAILABLE"
        assert ledger.in_transaction
        ledger.rollback()
        assert admit(wire, ARTIFACT, request, pins, grants, NOW, ledger) == "ACCEPTED"
    ledger.close()
