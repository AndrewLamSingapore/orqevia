"""Opt-in local staging quota admission for the actual integration routers."""

import os

from fastapi import Depends, HTTPException

from .integration_auth import IntegrationPrincipal, require_evidence_client, require_portal_client


def _unavailable() -> HTTPException:
    return HTTPException(503, "integration quota unavailable")


def _admit(principal: IntegrationPrincipal) -> tuple[bool, int]:
    # Deliberately restricted to the disposable local staging database.
    password = os.environ.get("ORQEVIA_INTEGRATION_QUOTA_PASSWORD", "")
    if not password or principal.client_id is None:
        raise _unavailable()
    try:
        import psycopg
    except ImportError:
        raise _unavailable() from None
    try:
        with psycopg.connect(
            host="127.0.0.1",
            port=55432,
            dbname="orqevia_integration_quota",
            user="oq_integration_quota_runtime",
            password=password,
            connect_timeout=3,
            sslmode="disable",
            options="-c statement_timeout=3000 -c lock_timeout=2000",
        ) as connection:
            row = connection.execute(
                "SELECT * FROM orqevia_integration_quota.admit(%s)", (principal.client_id,)
            ).fetchone()
            if row is None or type(row[0]) is not bool or type(row[1]) is not int:
                raise _unavailable()
            if (row[0] and row[1] != 0) or (not row[0] and not 1 <= row[1] <= 3600):
                raise _unavailable()
            return row
    except (psycopg.Error, ValueError, OSError):
        raise _unavailable() from None


def enforce_quota(principal: IntegrationPrincipal) -> IntegrationPrincipal:
    mode = os.environ.get("ORQEVIA_INTEGRATION_QUOTA_MODE", "off")
    if mode == "off":
        return principal
    if mode != "local-staging" or principal.client_id is None:
        raise _unavailable()
    allowed, retry = _admit(principal)
    if not allowed:
        raise HTTPException(429, "integration quota exceeded", headers={"Retry-After": str(retry)})
    return principal


def require_portal_admission(
    principal: IntegrationPrincipal = Depends(require_portal_client),
) -> IntegrationPrincipal:
    return enforce_quota(principal)


def require_evidence_admission(
    principal: IntegrationPrincipal = Depends(require_evidence_client),
) -> IntegrationPrincipal:
    return enforce_quota(principal)
