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
