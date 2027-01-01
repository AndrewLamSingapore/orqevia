"""Offline survival primitives for ORQEVIA.

Three guarantees, as code rather than documentation:

A. LOCAL-FIRST - local identity, orchestration, memory, artifacts, governance and local model
   inference already live in ORQEVIA's own stores; this module adds the deliberate capability
   state machine so the runtime reports what is local, degraded or unavailable instead of
   inferring whole-system failure from one unreachable provider.

B. GRACEFUL DEGRADATION - internet-dependent work is classified (LOCAL_AVAILABLE,
   NETWORK_REQUIRED, PROVIDER_REQUIRED, DEFERABLE, NON_DEFERABLE) and reported as
   DEFERRED_OFFLINE rather than failed.

C. STORE-AND-FORWARD - consequential outbound operations are held in a durable queue with
   provenance and an idempotency key, and are reconciled on reconnect only after authority,
   dependency, relevance and idempotency are re-checked. Nothing is silently dropped, nothing
   is silently marked complete, and no external side effect is attempted while offline.

The module is deliberately stdlib-only and owns its own SQLite file so that an offline host
needs nothing beyond Python to keep queue state durable across restarts.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import time
import uuid
from contextlib import closing
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any, Callable

from .sqlite_connections import connect_rows
from .privacy_masking import credential_field, redact_secret_text

__all__ = [
    "CapabilityState",
    "DependencyClass",
    "QueueState",
    "DeferredOperation",
    "ReconcileResult",
    "OfflineSurvival",
    "OperationRejected",
]


class CapabilityState(str, Enum):
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"
    RECONNECTING = "RECONNECTING"


class DependencyClass(str, Enum):
    LOCAL_AVAILABLE = "LOCAL_AVAILABLE"
    NETWORK_REQUIRED = "NETWORK_REQUIRED"
    PROVIDER_REQUIRED = "PROVIDER_REQUIRED"
    DEFERABLE = "DEFERABLE"
    NON_DEFERABLE = "NON_DEFERABLE"


class QueueState(str, Enum):
    PENDING = "PENDING"
    DEFERRED_OFFLINE = "DEFERRED_OFFLINE"
    RECONCILING = "RECONCILING"
    RECONCILED = "RECONCILED"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"
    SUPERSEDED = "SUPERSEDED"
    REJECTED = "REJECTED"


_PENDING_STATES = (QueueState.PENDING.value, QueueState.DEFERRED_OFFLINE.value,
                   QueueState.RECONCILING.value, QueueState.FAILED.value)


class OperationRejected(ValueError):
    """Raised when an operation may not be queued (e.g. it embeds a secret)."""


# Operation names that always need the internet, the model provider, or neither.
DEFAULT_CLASSIFICATION: dict[str, DependencyClass] = {
    "portal.publish": DependencyClass.DEFERABLE,
    "github.push": DependencyClass.DEFERABLE,
    "github.pull_request": DependencyClass.DEFERABLE,
    "notification.send": DependencyClass.DEFERABLE,
    "external.api": DependencyClass.DEFERABLE,
    "web.research": DependencyClass.NETWORK_REQUIRED,
    "model.frontier": DependencyClass.PROVIDER_REQUIRED,
    "memory.index": DependencyClass.LOCAL_AVAILABLE,
    "artifact.write": DependencyClass.LOCAL_AVAILABLE,
    "objective.create": DependencyClass.LOCAL_AVAILABLE,
}

# Anything that looks like a credential must never be written into a queue payload.
SECRET_KEY_MARKERS = ("token", "secret", "password", "passwd", "credential", "api_key", "apikey", "authorization")


@dataclass(frozen=True)
class DeferredOperation:
    id: str
    objective_id: str
    operation_type: str
    payload_ref: str
    payload_digest: str
    idempotency_key: str
    authorization_ref: str
    dependency: DependencyClass
    created_at: float
    state: QueueState
    attempt_count: int
    last_error: str
    next_retry_at: float
    expires_at: float | None
    receipt: dict[str, Any] | None
    reconciled_at: float | None
    reason: str


@dataclass(frozen=True)
class ReconcileResult:
    operation_id: str
    state: QueueState
    executed: bool
    reason: str
    receipt: dict[str, Any] | None = None


def _digest(payload: dict[str, Any]) -> str:
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


def _credential_key(key: str) -> bool:
    return credential_field(key) or any(marker in key.lower() for marker in SECRET_KEY_MARKERS)


def _assert_no_secrets(value: Any) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            name = str(key)
            if _credential_key(name) or redact_secret_text(name) != name:
                raise OperationRejected("refusing to queue a credential-shaped field")
            _assert_no_secrets(child)
    elif isinstance(value, (list, tuple, set)):
        for child in value:
            _assert_no_secrets(child)
    elif isinstance(value, str) and redact_secret_text(value) != value:
        raise OperationRejected("refusing to queue recognized credential text")


def _redact_secrets(value: Any) -> Any:
    """Return a receipt-safe copy; drop secret-bearing keys and redact values."""
    if isinstance(value, dict):
        return {
            key: "<redacted>" if _credential_key(str(key)) else _redact_secrets(child)
            for key, child in value.items() if redact_secret_text(str(key)) == str(key)
        }
    if isinstance(value, list):
        return [_redact_secrets(child) for child in value]
    if isinstance(value, tuple):
        return tuple(_redact_secrets(child) for child in value)
    if isinstance(value, str):
        return redact_secret_text(value)
    if isinstance(value, float) and not math.isfinite(value):
        return None  # Missing/unusable measurement; never emit a non-JSON number.
    return value


class OfflineSurvival:
    """Capability state plus the durable store-and-forward queue."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        classification: dict[str, DependencyClass] | None = None,
        backoff_base_seconds: float = 30.0,
        backoff_max_seconds: float = 1800.0,
    ) -> None:
        if db_path is None:
            data = Path(os.getenv("ORQEVIA_DATA_DIR", "/data").strip() or "/data")
            data.mkdir(parents=True, exist_ok=True)
            db_path = data / "offline-queue.db"
        self.db_path = str(db_path)
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self.classification = dict(DEFAULT_CLASSIFICATION)
        if classification:
            self.classification.update(classification)
        self.backoff_base_seconds = float(backoff_base_seconds)
        self.backoff_max_seconds = float(backoff_max_seconds)
        self._state = CapabilityState.ONLINE
        self._network_available: bool | None = None
        self._provider_available: bool | None = None
        self._init()

    # ------------------------------------------------------------------ storage
    def connect(self) -> sqlite3.Connection:
        return connect_rows(self.db_path, timeout=20, check_same_thread=False, busy_timeout_ms=15000)

    def _init(self) -> None:
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(
                """
                CREATE TABLE IF NOT EXISTS deferred_operations(
                  id TEXT PRIMARY KEY,
                  objective_id TEXT NOT NULL,
                  operation_type TEXT NOT NULL,
                  payload_ref TEXT NOT NULL,
                  payload_digest TEXT NOT NULL,
                  idempotency_key TEXT NOT NULL UNIQUE,
                  authorization_ref TEXT NOT NULL,
                  dependency TEXT NOT NULL,
                  created_at REAL NOT NULL,
                  state TEXT NOT NULL,
                  attempt_count INTEGER NOT NULL DEFAULT 0,
                  last_error TEXT NOT NULL DEFAULT '',
                  next_retry_at REAL NOT NULL DEFAULT 0,
                  expires_at REAL,
                  receipt_json TEXT,
                  reconciled_at REAL,
                  reason TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS deferred_operations_state_idx
                  ON deferred_operations(state, next_retry_at);
                """
            )

    @staticmethod
    def _row_to_operation(row: sqlite3.Row) -> DeferredOperation:
        return DeferredOperation(
            id=row["id"],
            objective_id=row["objective_id"],
            operation_type=row["operation_type"],
            payload_ref=row["payload_ref"],
            payload_digest=row["payload_digest"],
            idempotency_key=row["idempotency_key"],
            authorization_ref=row["authorization_ref"],
            dependency=DependencyClass(row["dependency"]),
            created_at=row["created_at"],
            state=QueueState(row["state"]),
            attempt_count=row["attempt_count"],
            last_error=row["last_error"],
            next_retry_at=row["next_retry_at"],
            expires_at=row["expires_at"],
            receipt=json.loads(row["receipt_json"]) if row["receipt_json"] else None,
            reconciled_at=row["reconciled_at"],
            reason=row["reason"],
        )

    # ------------------------------------------------------------------ A/B: state
    @property
    def state(self) -> CapabilityState:
        return self._state

    def observe(self, *, network: bool, provider: bool) -> CapabilityState:
        """Record what is reachable now and move the capability state deliberately.

        Local capability is never in question: a host with no internet is OFFLINE, not broken.
        """
        self._network_available = network
        self._provider_available = provider
        if network and provider:
            if self._state in (CapabilityState.OFFLINE, CapabilityState.DEGRADED, CapabilityState.RECONNECTING):
                self._state = CapabilityState.RECONNECTING
            else:
                self._state = CapabilityState.ONLINE
        elif not network and not provider:
            self._state = CapabilityState.OFFLINE
        else:
            self._state = CapabilityState.DEGRADED
        return self._state

    def confirm_online(self) -> CapabilityState:
        """Finish the reconnect handshake once cloud capability has been health-checked."""
        if self._state is not CapabilityState.RECONNECTING:
            raise RuntimeError(f"cannot confirm ONLINE from {self._state.value}")
        self._state = CapabilityState.ONLINE
        return self._state

    def classify(self, operation_type: str) -> DependencyClass:
        return self.classification.get(operation_type, DependencyClass.NON_DEFERABLE)

    def offline_actions(
        self,
        *,
        local_model_ready: bool = False,
        memory_ready: bool = False,
        local_tools_ready: bool = False,
    ) -> dict[str, Any]:
        """What the operator-facing surface should say while this state is active."""
        if self._state is CapabilityState.ONLINE:
            disposition = {name: "AVAILABLE" for name in self.classification}
        elif self._state is CapabilityState.OFFLINE:
            disposition = {}
            for name, dependency in self.classification.items():
                if dependency is DependencyClass.LOCAL_AVAILABLE:
                    disposition[name] = "AVAILABLE"
                elif dependency is DependencyClass.PROVIDER_REQUIRED:
                    disposition[name] = "DEFERRED_OFFLINE"
                else:
                    disposition[name] = "DEFERRED_OFFLINE"
        else:
            disposition = {}
            for name, dependency in self.classification.items():
                if dependency is DependencyClass.LOCAL_AVAILABLE:
                    disposition[name] = "AVAILABLE"
                elif dependency is DependencyClass.NETWORK_REQUIRED and self._network_available is True:
                    disposition[name] = "AVAILABLE"
                elif dependency is DependencyClass.PROVIDER_REQUIRED and self._provider_available is True:
                    disposition[name] = "AVAILABLE"
                else:
                    disposition[name] = "DEGRADED"
        pending_count = self.pending_count()
        return {
            "mode": "OFFLINE — LOCAL INTELLIGENCE" if self._state is CapabilityState.OFFLINE else self._state.value,
            "internet": "AVAILABLE" if self._network_available is True else "UNAVAILABLE" if self._network_available is False else "UNKNOWN",
            "cloud_model": "AVAILABLE" if self._provider_available is True else "UNAVAILABLE" if self._provider_available is False else "UNKNOWN",
            "local_model": "READY" if local_model_ready else "UNVERIFIED",
            "memory": "READY" if memory_ready else "UNVERIFIED",
            "local_tools": "READY" if local_tools_ready else "UNVERIFIED",
            "portal_sync": f"{pending_count} ITEMS QUEUED",
            "pending_count": pending_count,
            "actions": disposition,
        }

    # ------------------------------------------------------------------ C: queue
    def enqueue(
        self,
        *,
        objective_id: str,
        operation_type: str,
        payload_ref: str,
        idempotency_key: str,
        authorization_ref: str,
        payload: dict[str, Any] | None = None,
        dependency: DependencyClass | None = None,
        now: float | None = None,
        expires_at: float | None = None,
    ) -> DeferredOperation:
        """Persist an operation for later reconciliation. Never executed here."""
        payload = payload or {}
        _assert_no_secrets(payload)
        for value in (objective_id, operation_type, payload_ref, idempotency_key, authorization_ref):
            _assert_no_secrets(value)
        if expires_at is not None and not math.isfinite(expires_at):
            raise OperationRejected("expiry must be finite")
        moment = time.time() if now is None else float(now)
        resolved_dependency = dependency or self.classify(operation_type)
        if resolved_dependency is DependencyClass.LOCAL_AVAILABLE:
            raise OperationRejected(f"{operation_type} is local; it must not be deferred")
        if resolved_dependency is DependencyClass.NON_DEFERABLE:
            raise OperationRejected(f"{operation_type} is unknown or non-deferable; refusing to queue it")
        with closing(self.connect()) as db, db:
            # Serialize lookup and insertion across processes.
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT * FROM deferred_operations WHERE idempotency_key=?", (idempotency_key,)
            ).fetchone()
            if existing:
                if (
                    existing["objective_id"] != objective_id
                    or existing["operation_type"] != operation_type
                    or existing["payload_ref"] != payload_ref
                    or existing["payload_digest"] != _digest(payload)
                    or existing["authorization_ref"] != authorization_ref
                    or existing["dependency"] != resolved_dependency.value
                    or existing["expires_at"] != expires_at
                ):
                    raise OperationRejected("idempotency key is already bound to a different operation")
                return self._row_to_operation(existing)
            operation_id = str(uuid.uuid4())
            state = QueueState.DEFERRED_OFFLINE if self._state in (CapabilityState.OFFLINE, CapabilityState.DEGRADED) else QueueState.PENDING
            db.execute(
                "INSERT INTO deferred_operations("
                "id,objective_id,operation_type,payload_ref,payload_digest,idempotency_key,authorization_ref,"
                "dependency,created_at,state,attempt_count,last_error,next_retry_at,expires_at,receipt_json,reconciled_at,reason"
                ") VALUES(?,?,?,?,?,?,?,?,?,?,0,'',?,?,NULL,NULL,'')",
                (
                    operation_id,
                    objective_id,
                    operation_type,
                    payload_ref,
                    _digest(payload),
                    idempotency_key,
                    authorization_ref,
                    resolved_dependency.value,
                    moment,
                    state.value,
                    moment,
                    expires_at,
                ),
            )
        return self.get(operation_id)

    def get(self, operation_id: str) -> DeferredOperation:
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT * FROM deferred_operations WHERE id=?", (operation_id,)).fetchone()
        if row is None:
            raise KeyError(operation_id)
        return self._row_to_operation(row)

    def all(self) -> list[DeferredOperation]:
        with closing(self.connect()) as db, db:
            rows = db.execute("SELECT * FROM deferred_operations ORDER BY created_at").fetchall()
        return [self._row_to_operation(row) for row in rows]

    def pending(self) -> list[DeferredOperation]:
        with closing(self.connect()) as db, db:
            rows = db.execute(
                "SELECT * FROM deferred_operations WHERE state IN (?,?,?,?) ORDER BY created_at", _PENDING_STATES
            ).fetchall()
        return [self._row_to_operation(row) for row in rows]

    def pending_count(self) -> int:
        with closing(self.connect()) as db, db:
            return db.execute(
                "SELECT COUNT(*) FROM deferred_operations WHERE state IN (?,?,?,?)", _PENDING_STATES
            ).fetchone()[0]

    def _update(self, operation_id: str, **fields: Any) -> None:
        if not fields:
            return
        # Only reconciliation state may change through this helper.
        # Identity, authorization and payload bindings remain immutable here.
        allowed = {"state", "reason", "next_retry_at", "receipt_json",
                   "reconciled_at", "attempt_count", "last_error"}
        if fields.keys() - allowed:
            raise ValueError("unsupported deferred operation update field")
        columns = ", ".join(f"{name}=?" for name in fields)
        with closing(self.connect()) as db, db:
            db.execute(f"UPDATE deferred_operations SET {columns} WHERE id=?", (*fields.values(), operation_id))

    def _claim(self, operation: DeferredOperation, *, now: float) -> bool:
        """Claim once; interrupted or long-running dispatches cannot be safely replayed."""
        lease_until = now + 300.0
        with closing(self.connect()) as db, db:
            cursor = db.execute(
                "UPDATE deferred_operations SET state=?, next_retry_at=?, reason=? "
                "WHERE id=? AND state IN (?,?) AND next_retry_at<=? "
                "AND (expires_at IS NULL OR expires_at>?)",
                (
                    QueueState.RECONCILING.value,
                    lease_until,
                    "claimed for reconciliation",
                    operation.id,
                    QueueState.PENDING.value,
                    QueueState.DEFERRED_OFFLINE.value,
                    now,
                    now,
                ),
            )
            return cursor.rowcount == 1

    def expire(self, *, now: float | None = None) -> list[str]:
        """Mark expired operations explicitly; they are never executed afterwards."""
        moment = time.time() if now is None else float(now)
        # Never mark a claimed or ambiguously failed dispatch as never executed.
        # The conditional update also prevents a race with another reconciler.
        with closing(self.connect()) as db, db:
            rows = db.execute(
                "UPDATE deferred_operations SET state=?, reason=? "
                "WHERE state IN (?,?) AND expires_at IS NOT NULL AND expires_at<=? RETURNING id",
                (
                    QueueState.EXPIRED.value,
                    "expired before reconciliation",
                    QueueState.PENDING.value,
                    QueueState.DEFERRED_OFFLINE.value,
                    moment,
                ),
            ).fetchall()
        return [row["id"] for row in rows]

    def reconcile(
        self,
        *,
        executors: dict[str, Callable[[DeferredOperation], dict[str, Any]]],
        authority_valid: Callable[[DeferredOperation], bool],
        still_relevant: Callable[[DeferredOperation], bool] | None = None,
        remote_applied: Callable[[DeferredOperation], bool] | None = None,
        dependency_available: Callable[[DeferredOperation], bool] | None = None,
        now: float | None = None,
        limit: int = 25,
    ) -> list[ReconcileResult]:
        """Reconcile queued work in the mandated order.

        RELOAD -> REVALIDATE AUTHORITY -> REVALIDATE DEPENDENCIES -> RELEVANCE -> IDEMPOTENCY ->
        EXECUTE ONCE -> VERIFY REMOTE ACCEPTANCE -> RECEIPT -> RECONCILED.

        Authority revocation and staleness stop execution. Remote-side application is detected
        and recorded without duplicating the side effect. Failures retain the item with accurate
        reconciliation state; failed dispatches are never automatically replayed. Interrupted claims
        remain held for operator reconciliation. Unknown operation types are non-deferable and fail loudly rather than being
        silently completed.
        """
        moment = time.time() if now is None else float(now)
        if self._state is CapabilityState.OFFLINE:
            return []
        # DEGRADED means some dependencies may be usable (for example Internet
        # works while a model provider does not). Never guess: a caller must
        # explicitly revalidate each operation's dependency in that state.
        if self._state is not CapabilityState.ONLINE and dependency_available is None:
            return []
        self.expire(now=moment)
        due = [
            operation
            for operation in self.pending()
            if operation.state in (QueueState.PENDING, QueueState.DEFERRED_OFFLINE, QueueState.FAILED)
            and operation.next_retry_at <= moment
        ][:limit]
        results: list[ReconcileResult] = []
        for operation in due:
            # A failed dispatch may already have had an external effect.
            # Positive read-only confirmation can reconcile it, but negative or
            # missing lookup evidence cannot authorize automatic replay.
            if operation.state is QueueState.FAILED:
                if remote_applied is None or authority_valid(operation) is not True:
                    continue
                if dependency_available is not None and dependency_available(operation) is not True:
                    continue
                if remote_applied(operation) is not True:
                    continue
                receipt = {"already_applied": True, "idempotency_key": operation.idempotency_key}
                with closing(self.connect()) as db, db:
                    cursor = db.execute(
                        "UPDATE deferred_operations SET state=?, receipt_json=?, reconciled_at=?, reason=? "
                        "WHERE id=? AND state=?",
                        (
                            QueueState.RECONCILED.value,
                            json.dumps(receipt, sort_keys=True),
                            moment,
                            "remote application confirmed after uncertain failure; not replayed",
                            operation.id,
                            QueueState.FAILED.value,
                        ),
                    )
                if cursor.rowcount == 1:
                    results.append(ReconcileResult(operation.id, QueueState.RECONCILED, False, "already_applied", receipt))
                continue
            if not self._claim(operation, now=moment):
                continue
            if authority_valid(operation) is not True:
                self._update(
                    operation.id,
                    state=QueueState.SUPERSEDED.value,
                    reason="authority changed while offline; not executed",
                )
                results.append(ReconcileResult(operation.id, QueueState.SUPERSEDED, False, "authority_invalid"))
                continue
            if dependency_available is not None and dependency_available(operation) is not True:
                self._update(
                    operation.id,
                    state=QueueState.DEFERRED_OFFLINE.value,
                    reason="required dependency is not currently verified",
                    next_retry_at=moment,
                )
                results.append(ReconcileResult(operation.id, QueueState.DEFERRED_OFFLINE, False, "dependency_unavailable"))
                continue
            executor = executors.get(operation.operation_type)
            if executor is None:
                self._fail(
                    operation,
                    moment,
                    "no executor registered for operation type; classified NON_DEFERABLE",
                    terminal=True,
                )
                results.append(ReconcileResult(operation.id, QueueState.FAILED, False, "unknown_operation_type"))
                continue
            if still_relevant is not None and still_relevant(operation) is not True:
                self._update(
                    operation.id,
                    state=QueueState.SUPERSEDED.value,
                    reason="no longer relevant; not executed blindly",
                )
                results.append(ReconcileResult(operation.id, QueueState.SUPERSEDED, False, "stale"))
                continue
            if remote_applied is not None and remote_applied(operation) is True:
                receipt = {"already_applied": True, "idempotency_key": operation.idempotency_key}
                self._update(
                    operation.id,
                    state=QueueState.RECONCILED.value,
                    receipt_json=json.dumps(receipt, sort_keys=True),
                    reconciled_at=moment,
                    reason="remote already holds this idempotency key; not duplicated",
                )
                results.append(ReconcileResult(operation.id, QueueState.RECONCILED, False, "already_applied", receipt))
                continue
            try:
                response = executor(operation) or {}
            except Exception as exc:  # noqa: BLE001 - retained, never swallowed silently
                self._fail(operation, moment, f"{type(exc).__name__}: {exc}")
                results.append(ReconcileResult(operation.id, QueueState.FAILED, False, "executor_error"))
                continue
            if not isinstance(response, dict) or response.get("accepted") is not True:
                detail = response.get('detail', 'no detail') if isinstance(response, dict) else 'invalid response'
                self._fail(operation, moment, f"remote did not accept: {_redact_secrets(detail)}")
                results.append(ReconcileResult(operation.id, QueueState.FAILED, False, "not_accepted"))
                continue
            receipt = _redact_secrets({key: value for key, value in response.items() if key != "accepted"})
            self._update(
                operation.id,
                state=QueueState.RECONCILED.value,
                receipt_json=json.dumps(receipt, sort_keys=True),
                reconciled_at=moment,
                attempt_count=operation.attempt_count + 1,
                last_error="",
                reason="executed once and acknowledged by the remote side",
            )
            results.append(ReconcileResult(operation.id, QueueState.RECONCILED, True, "executed", receipt))
        return results

    def reconcile_interrupted(
        self,
        operation_id: str,
        *,
        authority_valid: Callable[[DeferredOperation], bool],
        dispatch_quiescent: Callable[[DeferredOperation], bool],
        remote_receipt: Callable[[DeferredOperation], dict[str, Any] | None],
        now: float | None = None,
    ) -> ReconcileResult:
        """Read-only recovery via trusted, server-supplied verification adapters.

        Quiescence must establish the original dispatcher has stopped, not
        merely that a lease expired. This method never invokes an executor or
        authorizes a retry. Callers must authenticate the operator and adapters;
        receipt fields alone do not authenticate the remote source.
        """
        moment = time.time() if now is None else float(now)
        operation = self.get(operation_id)
        if operation.state is not QueueState.RECONCILING:
            raise OperationRejected("only interrupted claims can be recovered here")
        if self._state is not CapabilityState.ONLINE or moment < operation.next_retry_at:
            return ReconcileResult(operation.id, operation.state, False, "recovery_not_ready")
        try:
            if authority_valid(operation) is not True or dispatch_quiescent(operation) is not True:
                return ReconcileResult(operation.id, operation.state, False, "recovery_not_authorized")
            proof = remote_receipt(operation)
        except Exception:
            return ReconcileResult(operation.id, operation.state, False, "recovery_verifier_unavailable")
        if (
            type(proof) is not dict
            or proof.get("accepted") is not True
            or proof.get("idempotency_key") != operation.idempotency_key
            or proof.get("operation_type") != operation.operation_type
            or proof.get("payload_digest") != operation.payload_digest
            or not isinstance(proof.get("receipt_id"), str)
            or not 1 <= len(proof["receipt_id"].strip()) <= 200
            or len(proof["receipt_id"]) > 200
            or redact_secret_text(proof["receipt_id"]) != proof["receipt_id"]
        ):
            return ReconcileResult(operation.id, operation.state, False, "remote_confirmation_missing")
        # Store only bounded identity fields, never arbitrary remote response data.
        receipt = {
            "already_applied": True,
            "idempotency_key": operation.idempotency_key,
            "operation_type": operation.operation_type,
            "payload_digest": operation.payload_digest,
            "receipt_id": proof["receipt_id"],
            "recovery": "interrupted_dispatch",
        }
        with closing(self.connect()) as db, db:
            cursor = db.execute(
                "UPDATE deferred_operations SET state=?, receipt_json=?, reconciled_at=?, reason=? "
                "WHERE id=? AND state=? AND next_retry_at=?",
                (
                    QueueState.RECONCILED.value,
                    json.dumps(receipt, sort_keys=True),
                    moment,
                    "interrupted dispatch independently confirmed; no replay",
                    operation.id,
                    QueueState.RECONCILING.value,
                    operation.next_retry_at,
                ),
            )
        if cursor.rowcount != 1:
            current = self.get(operation.id)
            return ReconcileResult(current.id, current.state, False, "recovery_state_changed", current.receipt)
        return ReconcileResult(operation.id, QueueState.RECONCILED, False, "already_applied", receipt)

    def _fail(self, operation: DeferredOperation, moment: float, error: str, *, terminal: bool = False) -> None:
        attempts = operation.attempt_count + 1
        error = redact_secret_text(error)
        if terminal:
            self._update(
                operation.id,
                state=QueueState.FAILED.value,
                attempt_count=attempts,
                last_error=error,
                next_retry_at=float("inf"),
                reason="terminal: no retry path",
            )
            return
        delay = min(self.backoff_base_seconds * (2 ** (attempts - 1)), self.backoff_max_seconds)
        self._update(
            operation.id,
            state=QueueState.FAILED.value,
            attempt_count=attempts,
            last_error=error,
            next_retry_at=moment + delay,
            reason="uncertain remote outcome; automatic replay prohibited",
        )
