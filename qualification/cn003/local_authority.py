"""Disposable CN-003 identity boundary candidate; not a production identity provider."""

from __future__ import annotations

import hashlib
import secrets
import threading
import time
from dataclasses import dataclass

from scripts.cn001_maxwell_reference import execute

ISSUER = "cn003-local-fixture"
AUDIENCE = "cn003-synthetic-workload"
TENANT = "synthetic-enterprise"


class AuthorizationDenied(PermissionError):
    """A generic denial, intentionally without credential or account details."""


@dataclass(frozen=True)
class Session:
    subject: str
    role: str
    expires_at: float


class LocalAuthority:
    """Operator-provisioned, process-local sessions for a single synthetic tenant.

    Provision and revoke are trusted operator methods, not network routes.
    The lock linearizes authorization, bounded execution, and revocation.
    No owner credentials, persistent accounts or public ingress are supported.
    """

    def __init__(self):
        self._sessions = {}
        self._lock = threading.Lock()
        self._audit = []
        self._principals = {"fixture-operator": "operator", "fixture-viewer": "viewer"}

    def provision(self, subject: str, ttl_seconds: int = 60) -> str:
        if subject not in self._principals or type(ttl_seconds) is not int or not 1 <= ttl_seconds <= 300:
            raise AuthorizationDenied("access denied")
        with self._lock:
            now = time.monotonic()
            self._sessions = {key: value for key, value in self._sessions.items() if value.expires_at > now}
            if len(self._sessions) >= 32:
                raise AuthorizationDenied("access denied")
            token = secrets.token_urlsafe(32)
            self._sessions[self._digest(token)] = Session(subject, self._principals[subject], now + ttl_seconds)
            return token

    @staticmethod
    def _digest(token: str) -> str:
        if not isinstance(token, str) or len(token) != 43 or not token.isascii():
            raise AuthorizationDenied("access denied")
        return hashlib.sha256(token.encode("ascii")).hexdigest()

    def revoke(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(self._digest(token), None)

    def _record(self, outcome: str, subject: str | None = None) -> None:
        # Bounded, in-memory metadata only; never store tokens or request contents.
        self._audit.append({"outcome": outcome, "subject": subject, "tenant": TENANT})
        if len(self._audit) > 128:
            self._audit.pop(0)

    def audit_snapshot(self) -> list:
        with self._lock:
            return [dict(event) for event in self._audit]

    def dispatch(self, token: str, raw: bytes, *, issuer: str, audience: str, tenant: str) -> dict:
        with self._lock:
            session = None
            try:
                if (issuer, audience, tenant) != (ISSUER, AUDIENCE, TENANT):
                    raise AuthorizationDenied("access denied")
                session = self._sessions.get(self._digest(token))
                if session is None or session.expires_at <= time.monotonic() or session.role != "operator":
                    raise AuthorizationDenied("access denied")
            except AuthorizationDenied:
                self._record("DENIED")
                raise
            try:
                result = execute(raw)
            except Exception:
                self._record("EXECUTION_FAILED", session.subject)
                raise
            self._record("EXECUTED", session.subject)
            return {
                "authorization": {
                    "issuer": ISSUER,
                    "audience": AUDIENCE,
                    "tenant": TENANT,
                    "subject": session.subject,
                    "role": session.role,
                },
                "execution": result,
            }
