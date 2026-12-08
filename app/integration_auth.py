"""Backend integration authentication with explicit, opt-in service identities."""

from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
from uuid import UUID

from fastapi import Header, HTTPException


_SCOPES = frozenset({"portal", "evidence"})
_MAX_CLIENTS = 32
_MAX_CONFIG_BYTES = 16384


@dataclass(frozen=True)
class IntegrationPrincipal:
    client_id: UUID | None
    scopes: frozenset[str]


def _unavailable() -> HTTPException:
    return HTTPException(503, "ORQEVIA integration authentication is not configured")


def _denied() -> HTTPException:
    return HTTPException(401, "invalid integration token")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate configuration key")
        result[key] = value
    return result


def _configured_clients(raw: str) -> tuple[tuple[IntegrationPrincipal, str], ...]:
    if not raw or len(raw) > _MAX_CONFIG_BYTES:
        raise _unavailable()
    try:
        rows = json.loads(raw, object_pairs_hook=_unique_object)
        if not isinstance(rows, list) or not 1 <= len(rows) <= _MAX_CLIENTS:
            raise ValueError("invalid client count")
        clients = []
        identities = set()
        digests = set()
        for row in rows:
            if not isinstance(row, dict) or set(row) != {"client_id", "token_sha256", "scopes"}:
                raise ValueError("invalid client record")
            if not isinstance(row["client_id"], str):
                raise ValueError("invalid identity")
            identity = UUID(row["client_id"])
            digest = row["token_sha256"]
            scopes = row["scopes"]
            if (
                identity.int == 0
                or str(identity) != row["client_id"]
                or identity in identities
                or not isinstance(digest, str)
                or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                or digest in digests
                or not isinstance(scopes, list)
                or not scopes
                or len(scopes) > len(_SCOPES)
                or any(not isinstance(scope, str) or scope not in _SCOPES for scope in scopes)
                or len(set(scopes)) != len(scopes)
            ):
                raise ValueError("invalid client configuration")
            identities.add(identity)
            digests.add(digest)
            clients.append((IntegrationPrincipal(identity, frozenset(scopes)), digest))
        return tuple(clients)
    except (ValueError, TypeError, RecursionError):
        raise _unavailable() from None


def _supplied_token(authorization: list[str] | None) -> str:
    if authorization is None or len(authorization) != 1:
        raise _denied()
    scheme, _, supplied = authorization[0].partition(" ")
    if scheme.lower() != "bearer" or not supplied or not supplied.isascii():
        raise _denied()
    return supplied


def require_integration_token(
    authorization: list[str] | None = Header(default=None),
) -> IntegrationPrincipal:
    mode = os.environ.get("ORQEVIA_INTEGRATION_AUTH_MODE", "shared")
    expected = os.environ.get("ORQEVIA_INTEGRATION_TOKEN", "")
    raw_clients = os.environ.get("ORQEVIA_INTEGRATION_CLIENTS_JSON", "")
    if mode == "shared":
        if not expected or not expected.isascii() or raw_clients:
            raise _unavailable()
        supplied = _supplied_token(authorization)
        if not hmac.compare_digest(supplied, expected):
            raise _denied()
        # A shared credential cannot establish an individual client identity.
        return IntegrationPrincipal(None, _SCOPES)
    if mode != "scoped" or expected:
        raise _unavailable()
    clients = _configured_clients(raw_clients)
    supplied = _supplied_token(authorization)
    if not 32 <= len(supplied) <= 256 or not supplied.isprintable() or any(c.isspace() for c in supplied):
        raise _denied()
    digest = hashlib.sha256(supplied.encode("ascii")).hexdigest()
    matched = None
    for principal, expected_digest in clients:
        if hmac.compare_digest(digest, expected_digest):
            matched = principal
    if matched is None:
        raise _denied()
    return matched


def _require_scope(scope: str, authorization: list[str] | None) -> IntegrationPrincipal:
    principal = require_integration_token(authorization)
    if scope not in principal.scopes:
        raise HTTPException(403, "integration scope denied")
    return principal


def require_portal_client(
    authorization: list[str] | None = Header(default=None),
) -> IntegrationPrincipal:
    return _require_scope("portal", authorization)


def require_evidence_client(
    authorization: list[str] | None = Header(default=None),
) -> IntegrationPrincipal:
    return _require_scope("evidence", authorization)
