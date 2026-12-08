"""Explicit staging record boundary; no migration of existing owner data."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import sqlite3
import stat
from uuid import UUID

from fastapi import HTTPException

from .integration_auth import IntegrationPrincipal, _unique_object


_TENANT_ROOT = Path("/run/orqevia-integration/tenant-data")


@dataclass(frozen=True)
class TenantStore:
    tenant_id: UUID
    path: Path


def _unavailable() -> HTTPException:
    return HTTPException(503, "integration record storage unavailable")


def _canonical_uuid(value) -> UUID:
    if not isinstance(value, str):
        raise ValueError("invalid identifier")
    identity = UUID(value)
    if identity.int == 0 or str(identity) != value:
        raise ValueError("invalid identifier")
    return identity


def record_store(principal: IntegrationPrincipal) -> TenantStore | None:
    mode = os.environ.get("ORQEVIA_INTEGRATION_RECORD_MODE", "legacy")
    if mode == "legacy":
        return None
    if mode != "tenant-staging":
        raise _unavailable()
    if principal.client_id is None:
        raise HTTPException(403, "integration record access denied")
    raw = os.environ.get("ORQEVIA_INTEGRATION_TENANT_BINDINGS_JSON", "")
    try:
        if not raw or len(raw) > 16384:
            raise ValueError("invalid bindings")
        data = json.loads(raw, object_pairs_hook=_unique_object)
        if not isinstance(data, dict) or not 1 <= len(data) <= 32:
            raise ValueError("invalid bindings")
        bindings = {_canonical_uuid(key): _canonical_uuid(value) for key, value in data.items()}
    except (ValueError, TypeError, RecursionError):
        raise _unavailable() from None
    tenant = bindings.get(principal.client_id)
    if tenant is None:
        raise HTTPException(403, "integration record access denied")
    # Stores and their private directory are provisioned by a trusted operator.
    # The authenticated mapping, never an HTTP header or body, chooses the path.
    path = _TENANT_ROOT / f"{tenant}.sqlite3"
    try:
        root = _TENANT_ROOT.lstat()
        file = path.lstat()
        if (
            not stat.S_ISDIR(root.st_mode)
            or root.st_uid != os.geteuid()
            or root.st_mode & 0o077
            or not stat.S_ISREG(file.st_mode)
            or file.st_uid != os.geteuid()
            or file.st_mode & 0o077
            or file.st_nlink != 1
        ):
            raise ValueError("unsafe tenant store")
    except (OSError, ValueError, AttributeError):
        raise _unavailable() from None
    return TenantStore(tenant, path)


def legacy_delivery_allowed() -> bool:
    return os.environ.get("ORQEVIA_INTEGRATION_RECORD_MODE", "legacy") == "legacy"


def connect_records(store: TenantStore | None) -> sqlite3.Connection:
    if store is None:
        if not legacy_delivery_allowed():
            raise _unavailable()
        from .integration_storage import database_path

        connection = sqlite3.connect(database_path(), timeout=20)
    else:
        try:
            connection = sqlite3.connect(store.path.as_uri() + "?mode=rw", uri=True, timeout=20)
        except (sqlite3.Error, ValueError):
            raise _unavailable() from None
    connection.row_factory = sqlite3.Row
    return connection
