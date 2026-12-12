"""Negative producer-policy qualification using synthetic principals only."""

from dataclasses import replace

import pytest

from app.portfolio_producer_policy import ProducerGrant, authorize_event


GRANT = ProducerGrant(
    "fixture-principal", "velyqua", frozenset({"velyqua.observation.recorded"}), "fixture-tenant", "E1"
)


def event(**changes):
    return {
        "schema_version": "1.0.0",
        "event_id": "producer-policy-fixture",
        "event_type": "velyqua.observation.recorded",
        "source": "velyqua",
        "occurred_at": "2026-12-12T00:00:00Z",
        "correlation_id": "synthetic",
        "evidence_level": "E1",
        "provenance": ["synthetic:policy-fixture"],
        "payload": {"synthetic": True},
        **changes,
    }


def authorize(value, *, principal=GRANT.principal, tenant=GRANT.tenant, grants=(GRANT,)):
    return authorize_event(value, principal=principal, tenant=tenant, grants=grants)


def test_exact_active_grant_allows_only_declared_scope():
    assert authorize(event()) == event()
    assert authorize(event(evidence_level="E0")) == event(evidence_level="E0")


@pytest.mark.parametrize(
    "changes",
    [
        {"source": "the-portal"},
        {"event_type": "velyqua.experiment.completed"},
        {"event_type": "velyqua.observation.recorded.extra"},
        {"evidence_level": "E2"},
        {"evidence_level": "E5"},
    ],
)
def test_source_event_and_evidence_violations(changes):
    with pytest.raises(PermissionError):
        authorize(event(**changes))


@pytest.mark.parametrize(
    "context",
    [
        {"principal": ""},
        {"principal": "different"},
        {"tenant": ""},
        {"tenant": "different"},
        {"grants": ()},
        {"grants": (GRANT, GRANT)},
        {"grants": (replace(GRANT, active=False),)},
        {"grants": (replace(GRANT, max_evidence="invalid"),)},
    ],
)
def test_missing_ambiguous_or_revoked_grant(context):
    with pytest.raises(PermissionError):
        authorize(event(), **context)


def test_unknown_source_cannot_expand_contract():
    with pytest.raises(ValueError):
        authorize(event(source="sky-tablet"))


def test_untrusted_payload_cannot_supply_identity():
    value = event(payload={"principal": GRANT.principal, "tenant": GRANT.tenant})
    with pytest.raises(PermissionError):
        authorize(value, principal="impostor", tenant="other")
