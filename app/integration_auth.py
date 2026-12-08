"""Backend integration authentication with explicit, opt-in service identities."""

from dataclasses import dataclass
import hashlib
import hmac
import json
import os
import re
import stat
import time
from uuid import UUID

from fastapi import Header, HTTPException


_SCOPES = frozenset({"portal", "evidence"})
_MAX_CLIENTS = 32
_MAX_CONFIG_BYTES = 16384
_CLIENT_FILE = "/run/orqevia-integration/clients.json"
_MAX_CREDENTIAL_LIFETIME = 90 * 86400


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


def _read_client_file() -> str:
    # Linux staging only: require a trusted directory mount and atomic replacement.
    # Never follow symlinks or read special files, and never fall back to cached data.
    try:
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        with os.fdopen(os.open(_CLIENT_FILE, flags), "rb") as stream:
            metadata = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(metadata.st_mode)
                or metadata.st_uid not in {0, os.geteuid()}
                or metadata.st_mode & 0o077
                or not 1 <= metadata.st_size <= _MAX_CONFIG_BYTES
            ):
                raise ValueError("unsafe client file")
            data = stream.read(_MAX_CONFIG_BYTES + 1)
        if not 1 <= len(data) <= _MAX_CONFIG_BYTES:
            raise ValueError("invalid client file size")
        return data.decode("utf-8")
    except (OSError, ValueError, AttributeError):
        raise _unavailable() from None


def _configured_clients(
    raw: str, *, lifecycle: bool = False
) -> tuple[tuple[IntegrationPrincipal, str], ...]:
    if not raw or len(raw) > _MAX_CONFIG_BYTES:
        raise _unavailable()
    try:
        rows = json.loads(raw, object_pairs_hook=_unique_object)
        if not isinstance(rows, list) or not 1 <= len(rows) <= _MAX_CLIENTS:
            raise ValueError("invalid client count")
        clients = []
        identities = set()
        digests = set()
        now = int(time.time())
        for row in rows:
            expected = {"client_id", "scopes", "credentials" if lifecycle else "token_sha256"}
            if not isinstance(row, dict) or set(row) != expected:
                raise ValueError("invalid client record")
            if not isinstance(row["client_id"], str):
                raise ValueError("invalid identity")
            identity = UUID(row["client_id"])
            scopes = row["scopes"]
            if (
                identity.int == 0
                or str(identity) != row["client_id"]
                or identity in identities
                or not isinstance(scopes, list)
                or not scopes
                or len(scopes) > len(_SCOPES)
                or any(not isinstance(scope, str) or scope not in _SCOPES for scope in scopes)
                or len(set(scopes)) != len(scopes)
            ):
                raise ValueError("invalid client configuration")
            identities.add(identity)
            principal = IntegrationPrincipal(identity, frozenset(scopes))
            if lifecycle:
                credentials = row["credentials"]
                if not isinstance(credentials, list) or not 1 <= len(credentials) <= 2:
                    raise ValueError("invalid credential count")
            else:
                credentials = [{"token_sha256": row["token_sha256"]}]
            for credential in credentials:
                if not isinstance(credential, dict):
                    raise ValueError("invalid credential")
                if lifecycle and set(credential) != {"token_sha256", "not_before", "expires_at", "revoked"}:
                    raise ValueError("invalid credential fields")
                digest = credential["token_sha256"]
                if (
                    not isinstance(digest, str)
                    or re.fullmatch(r"[0-9a-f]{64}", digest) is None
                    or digest in digests
                ):
                    raise ValueError("invalid credential digest")
                # Even revoked and expired digests must not alias another identity.
                digests.add(digest)
                if lifecycle:
                    lower, upper, revoked = credential["not_before"], credential["expires_at"], credential["revoked"]
                    if (
                        type(lower) is not int
                        or type(upper) is not int
                        or type(revoked) is not bool
                        or not 0 <= lower < upper <= 253402300799
                        or upper - lower > _MAX_CREDENTIAL_LIFETIME
                    ):
                        raise ValueError("invalid credential validity")
                    if revoked or not lower <= now < upper:
                        continue
                clients.append((principal, digest))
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
    if expected or mode not in {"scoped", "scoped-file"}:
        raise _unavailable()
    if mode == "scoped-file":
        if raw_clients:
            raise _unavailable()
        clients = _configured_clients(_read_client_file(), lifecycle=True)
    else:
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
