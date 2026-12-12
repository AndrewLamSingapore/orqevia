"""Pure authorization check for a future authenticated portfolio ingress.

The caller must resolve principal and tenant scope from trusted authentication,
not from the event envelope. No transport, credentials, or execution authority.
"""

from __future__ import annotations

from dataclasses import dataclass

from .generated.portfolio_contracts import assert_contract


@dataclass(frozen=True)
class ProducerGrant:
    principal: str
    source: str
    event_types: frozenset[str]
    tenant: str
    max_evidence: str
    active: bool = True


def authorize_event(event, *, principal, tenant, grants):
    """Validate the event and require one explicit active producer grant.

    Tenant is trusted ingress context; v1 has no tenant field. This policy
    therefore cannot prove tenant ownership of payload contents. An owning
    adapter must validate/project domain records before calling this function.
    """
    value = dict(assert_contract("portfolio-event-v1", dict(event)))
    if not isinstance(principal, str) or not principal or not isinstance(tenant, str) or not tenant:
        raise PermissionError("authenticated producer and tenant required")
    matches = [grant for grant in grants if grant.principal == principal and grant.tenant == tenant]
    if len(matches) != 1:
        raise PermissionError("unique producer grant required")
    grant = matches[0]
    if not grant.active:
        raise PermissionError("producer grant inactive")
    if value["source"] != grant.source:
        raise PermissionError("producer source mismatch")
    if value["event_type"] not in grant.event_types:
        raise PermissionError("event type not granted")
    levels = ("E0", "E1", "E2", "E3", "E4", "E5")
    if grant.max_evidence not in levels or levels.index(value["evidence_level"]) > levels.index(grant.max_evidence):
        raise PermissionError("evidence ceiling exceeded")
    return value
