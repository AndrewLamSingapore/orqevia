"""Portable Action Envelope, Evidence Ledger and reference SDK (v0.1).

This module is deliberately independent of PRIME.  It records evidence; it
does not create identity, authority, external truth or execution effects.
"""
from __future__ import annotations

import hashlib
import json
import mimetypes
import re
import sqlite3
import threading
import time
import uuid
import weakref
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

SCHEMA = "action-envelope.v0.1"
CLAIM_STATES = {"SYSTEM_VERIFIED", "OBSERVED", "SOURCE_SUPPORTED", "CALCULATED",
                "INFERRED", "PREDICTED", "UNKNOWN", "CONTRADICTED", "STALE"}
VERIFICATION_STATES = {"VERIFIED", "PARTIAL", "UNVERIFIED", "FAILED", "CONTRADICTED", "NOT_APPLICABLE"}
RELATIONS = {"SUPERSEDES", "CORRECTS", "INVALIDATES", "REPLACES", "RELATED_TO"}
ACTION_STATES = {"REQUESTED", "INVOKED", "COMPLETED", "FAILED", "CANCELLED"}


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def content_digest(value: bytes, algorithm: str = "sha256") -> dict[str, str]:
    if algorithm != "sha256":
        raise ValueError("unsupported digest algorithm")
    return {"algorithm": algorithm, "value": hashlib.sha256(value).hexdigest()}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4()}"


def _nonblank_text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_envelope(envelope: dict[str, Any], *, artifact_bytes: dict[str, bytes] | None = None,
                      observation_verifier=None) -> dict[str, Any]:
    """Validate structure and internal integrity, never unverifiable external facts."""
    errors: list[str] = []
    unresolved: list[str] = []
    if not isinstance(envelope,dict):
        return {"verdict":"INVALID","errors":["INVALID_SCHEMA:envelope_type"],"unresolved":[]}
    required = {"schema_version", "action_id", "objective", "actor", "authority", "started_at",
                "status", "inputs", "claims", "observations", "effects", "artifacts",
                "verification", "provenance", "relations"}
    if not required.issubset(envelope): errors.append("INVALID_SCHEMA:missing_fields")
    mapping_fields=("actor","authority","verification","provenance")
    list_fields=("inputs","claims","observations","effects","artifacts","relations")
    if any(not isinstance(envelope.get(field),dict) for field in mapping_fields):errors.append("INVALID_SCHEMA:mapping_field")
    if any(not isinstance(envelope.get(field),list) for field in list_fields):errors.append("INVALID_SCHEMA:list_field")
    if errors:
        return {"verdict":"INVALID","errors":sorted(set(errors)),"unresolved":[]}
    if any(not isinstance(item,dict) for field in list_fields for item in envelope[field]):
        return {"verdict":"INVALID","errors":["INVALID_SCHEMA:list_item"],"unresolved":[]}
    nested_lists=[*(claim.get("evidence_refs") for claim in envelope["claims"]),
                  *(effect.get("observation_refs") for effect in envelope["effects"]),
                  envelope["verification"].get("evidence")]
    if any(not isinstance(value,list) for value in nested_lists):
        return {"verdict":"INVALID","errors":["INVALID_SCHEMA:nested_list"],"unresolved":[]}
    if any(not isinstance(artifact.get("digest"),dict) for artifact in envelope["artifacts"]):
        return {"verdict":"INVALID","errors":["INVALID_SCHEMA:artifact_digest_type"],"unresolved":[]}
    # Check identifiers and enum values before hashing or set membership. IDs
    # must be unique across evidence namespaces, not merely within a list.
    if not _nonblank_text(envelope.get("objective")):
        errors.append("INVALID_SCHEMA:objective")

    evidence_keys = [
        *(item.get("observation_id") for item in envelope["observations"]),
        *(item.get("artifact_id") for item in envelope["artifacts"]),
    ]
    if not all(_nonblank_text(value) for value in evidence_keys):
        errors.append("INVALID_SCHEMA:evidence_identifier")
    elif len(set(evidence_keys)) != len(evidence_keys):
        errors.append("INVALID_SCHEMA:duplicate_evidence_identifier")
    if any(not _nonblank_text(ref) for refs in nested_lists for ref in refs):
        errors.append("INVALID_SCHEMA:reference_identifier")
    if not _nonblank_text(envelope.get("action_id")) or any(
        not _nonblank_text(item.get("record_id")) for item in envelope["relations"]
    ):
        errors.append("INVALID_SCHEMA:action_or_relation_identifier")
    state_values = [
        envelope.get("status"), envelope["verification"].get("state"),
        *(item.get("state") for item in envelope["claims"]),
        *(item.get("state") for item in envelope["effects"]),
        *(item.get("type") for item in envelope["relations"]),
    ]
    if any(not isinstance(value, str) for value in state_values):
        errors.append("INVALID_SCHEMA:state_type")
    try:
        canonical_bytes(envelope)
    except (ValueError, TypeError, UnicodeError, RecursionError):
        errors.append("INVALID_SCHEMA:noncanonical_json")
    if errors:
        return {"verdict": "INVALID", "errors": sorted(set(errors)), "unresolved": []}
    if envelope.get("schema_version") != SCHEMA: errors.append("INVALID_SCHEMA:version")
    if envelope.get("status") not in ACTION_STATES: errors.append("INVALID_SCHEMA:action_status")
    actor = envelope.get("actor", {})
    authority = envelope.get("authority", {})
    if not actor.get("type") or not actor.get("id"): errors.append("INVALID_SCHEMA:actor")
    if not authority.get("scope") or not authority.get("source"): errors.append("INVALID_SCHEMA:authority")
    observations = {item.get("observation_id"): item for item in envelope.get("observations", [])}
    artifacts = {item.get("artifact_id"): item for item in envelope.get("artifacts", [])}
    evidence_ids = set(observations) | set(artifacts)
    governed_observations: set[str] = set()
    for observation_id, observation in observations.items():
        proof = observation.get("verification_ref")
        if not isinstance(proof, dict) or proof.get("state") != "SYSTEM_VERIFIED":
            continue
        expected = content_digest(canonical_bytes(observation.get("value")))
        if proof.get("digest") != expected:
            errors.append("DIGEST_MISMATCH:observation:" + str(observation_id))
        elif observation_verifier is None:
            unresolved.append("host_verification_not_supplied:" + str(observation_id))
        elif observation_verifier(proof, observation) is True:
            governed_observations.add(observation_id)
        else:
            errors.append("INVALID_REFERENCE:unverified_observation:" + str(observation_id))
    for claim in envelope.get("claims", []):
        if claim.get("state") not in CLAIM_STATES: errors.append("INVALID_SCHEMA:claim_state")
        refs = claim.get("evidence_refs", [])
        if any(ref not in evidence_ids for ref in refs): errors.append("INVALID_REFERENCE:claim_evidence")
        if not refs and claim.get("state") in {"SYSTEM_VERIFIED", "OBSERVED", "SOURCE_SUPPORTED", "CALCULATED"}:
            errors.append("INVALID_REFERENCE:verified_claim_without_evidence")
        if claim.get("state") == "SYSTEM_VERIFIED" and (
            not any(ref in governed_observations for ref in refs)
            or any(ref in observations and ref not in governed_observations for ref in refs)
        ):
            errors.append("INVALID_REFERENCE:system_claim_without_host_verified_evidence")
        if not refs: unresolved.append("claim_without_evidence:" + str(claim.get("claim_id")))
    for effect in envelope.get("effects", []):
        effect_refs = effect.get("observation_refs", [])
        if any(ref not in observations for ref in effect_refs):
            errors.append("INVALID_REFERENCE:effect_observation")
        if effect.get("state") == "VERIFIED" and not effect_refs:
            errors.append("INVALID_REFERENCE:verified_effect_without_observation")
        if effect.get("state") == "VERIFIED" and any(ref not in governed_observations for ref in effect_refs):
            errors.append("INVALID_REFERENCE:verified_effect_without_host_verified_observation")
        if effect.get("state") not in {"REQUESTED", "INVOKED", "OBSERVED", "VERIFIED", "FAILED"}:
            errors.append("INVALID_SCHEMA:effect_state")
    for artifact_id, artifact in artifacts.items():
        digest = artifact.get("digest", {})
        if (digest.get("algorithm") != "sha256" or not isinstance(digest.get("value"), str)
                or re.fullmatch(r"[0-9a-f]{64}", digest["value"]) is None):
            errors.append("INVALID_SCHEMA:artifact_digest")
        if artifact_bytes and artifact_id in artifact_bytes:
            actual = content_digest(artifact_bytes[artifact_id])
            if actual != digest: errors.append("DIGEST_MISMATCH:" + str(artifact_id))
        else:
            unresolved.append("artifact_bytes_not_supplied:" + str(artifact_id))
    relation_targets = {item.get("record_id") for item in envelope.get("relations", [])}
    if envelope.get("action_id") in relation_targets: errors.append("INVALID_SUPERSESSION:self_reference")
    for relation in envelope.get("relations", []):
        if relation.get("type") not in RELATIONS: errors.append("INVALID_SUPERSESSION:relation")
    verification = envelope.get("verification", {})
    if verification.get("state") not in VERIFICATION_STATES: errors.append("INVALID_SCHEMA:verification_state")
    verification_refs = verification.get("evidence", [])
    if any(ref not in evidence_ids for ref in verification_refs):
        errors.append("INVALID_REFERENCE:verification_evidence")
    if verification.get("state") == "VERIFIED" and (unresolved or not verification_refs):
        errors.append("INVALID_REFERENCE:verified_with_unresolved_evidence")
    if verification.get("state") == "VERIFIED":
        for ref in verification_refs:
            if ref in observations and ref not in governed_observations:
                errors.append("INVALID_REFERENCE:unverified_observation")
    verdict = "INVALID" if errors else "UNVERIFIED" if unresolved else "VALID"
    return {"verdict": verdict, "errors": sorted(set(errors)), "unresolved": sorted(set(unresolved))}


def make_receipt(envelope: dict[str, Any], *, observation_verifier=None) -> dict[str, Any]:
    validation = validate_envelope(envelope, observation_verifier=observation_verifier)
    body = {"schema_version": "evidence-receipt.v0.1", "envelope": envelope,
            "validation": validation, "signature": None}
    return {**body, "digest": content_digest(canonical_bytes(body))}


def validate_receipt(receipt: dict[str, Any], *, artifact_bytes: dict[str, bytes] | None = None,
                     observation_verifier=None) -> dict[str, Any]:
    if not isinstance(receipt,dict):return {"verdict":"INVALID","errors":["INVALID_SCHEMA:receipt_type"],"unresolved":[]}
    body = {key: receipt.get(key) for key in ("schema_version", "envelope", "validation", "signature")}
    errors = []
    if receipt.get("schema_version") != "evidence-receipt.v0.1": errors.append("INVALID_SCHEMA:receipt")
    try:
        if receipt.get("digest") != content_digest(canonical_bytes(body)):
            errors.append("DIGEST_MISMATCH:receipt")
    except (ValueError, TypeError, UnicodeError, RecursionError):
        return {"verdict": "INVALID", "errors": ["INVALID_SCHEMA:noncanonical_json"], "unresolved": []}
    current = validate_envelope(receipt.get("envelope", {}), artifact_bytes=artifact_bytes,
                                observation_verifier=observation_verifier)
    if current["errors"]: errors.extend(current["errors"])
    verdict = "INVALID" if errors else current["verdict"]
    return {"verdict": verdict, "errors": sorted(set(errors)), "unresolved": current["unresolved"]}


def _envelope_identity_matches(envelope, action_id, namespace):
    """Bind the relational lookup identity to the hashed envelope identity."""
    if not isinstance(envelope, dict):
        return False
    provenance = envelope.get("provenance")
    return (envelope.get("action_id") == action_id
            and isinstance(provenance, dict)
            and provenance.get("namespace") == namespace)


def _read_bound_envelope(raw, action_id, namespace):
    envelope = json.loads(raw)
    if not _envelope_identity_matches(envelope, action_id, namespace):
        raise ValueError("LEDGER_INTEGRITY:envelope_identity")
    return envelope


class EvidenceLedger:
    """SQLite reference ledger: append-only events with a per-action hash chain."""

    _lock_registry = weakref.WeakValueDictionary()
    _lock_registry_guard = threading.Lock()

    def __init__(self, path: str | Path, *, read_only: bool = False):
        self.path = str(path)
        self.read_only = read_only
        # Coordinate only instances of the same ledger in this process.
        # SQLite remains authoritative across processes. Weak values avoid a
        # permanently growing path registry; no evidence is cached.
        lock_key = str(Path(self.path).resolve())
        with self._lock_registry_guard:
            self._lock = self._lock_registry.get(lock_key)
            if self._lock is None:
                self._lock = threading.RLock()
                self._lock_registry[lock_key] = self._lock
        if read_only:
            if not Path(self.path).is_file(): raise FileNotFoundError(self.path)
            return
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.executescript("""
            create table if not exists evidence_actions(
              action_id text primary key, namespace text not null, envelope_json text not null,
              envelope_digest text not null, revision integer not null, created_at text not null, updated_at text not null);
            create table if not exists evidence_events(
              sequence integer primary key autoincrement, event_id text unique not null,
              idempotency_key text unique not null, action_id text not null,
              event_type text not null, payload_json text not null, previous_digest text,
              event_digest text not null, created_at text not null,
              foreign key(action_id) references evidence_actions(action_id));
            create index if not exists evidence_action_events on evidence_events(action_id,sequence);
            """)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        target = Path(self.path).resolve().as_uri() + "?mode=ro" if self.read_only else self.path
        db = sqlite3.connect(target, timeout=10, uri=self.read_only)
        try:
            db.row_factory = sqlite3.Row
            db.execute("pragma foreign_keys=on")
            db.execute("pragma busy_timeout=10000")
            yield db
            db.commit()
        finally:
            db.close()

    def _idempotency_snapshot(self, db: sqlite3.Connection, key: str, *, probe: bool = True):
        """Read established replays without reserving SQLite's sole writer.

        A miss releases the read snapshot before acquiring the writer; the
        authoritative lookup is repeated under that reservation. Never upgrade
        a stale read transaction or carry its verification into a write.
        """
        lookup = ("select action_id,event_type,payload_json from evidence_events "
                  "where idempotency_key=?")
        if probe:
            db.execute("begin")
            existing = db.execute(lookup, (key,)).fetchone()
            if existing is not None:
                return existing
            db.rollback()
        db.execute("begin immediate")
        return db.execute(lookup, (key,)).fetchone()

    def create(self, *, namespace: str, objective: str, actor: dict[str, str], authority: dict[str, str],
               inputs: list[Any] | None = None, action_id: str | None = None,
               idempotency_key: str | None = None) -> dict[str, Any]:
        if not _nonblank_text(objective):
            raise ValueError("INVALID_SCHEMA:objective")
        requested_action_id = action_id
        action_id = action_id or _id("act")
        request_digest = content_digest(canonical_bytes({
            "namespace": namespace, "objective": objective, "actor": dict(actor),
            "authority": dict(authority), "inputs": inputs or [],
        }))["value"]
        envelope = {"schema_version": SCHEMA, "action_id": action_id, "objective": objective,
                    "actor": dict(actor), "authority": dict(authority), "started_at": _now(),
                    "completed_at": None, "status": "REQUESTED", "inputs": inputs or [],
                    "claims": [], "observations": [], "effects": [], "artifacts": [],
                    "verification": {"state": "UNVERIFIED", "evidence": []},
                    "provenance": {"record_owner": "HOST_SYSTEM", "namespace": namespace}, "relations": []}
        with self._lock, self._connect() as db:
            existing = self._idempotency_snapshot(
                db, idempotency_key or f"create:{action_id}",
                probe=bool(idempotency_key or requested_action_id),
            )
            if existing:
                previous = db.execute("select 1 from evidence_actions where action_id=? and namespace=?",
                                      (existing["action_id"], namespace)).fetchone()
                if previous is None:
                    raise KeyError("UNKNOWN_ACTION")
                if existing["event_type"] != "ACTION_CREATED" or (
                    requested_action_id is not None and requested_action_id != existing["action_id"]
                ):
                    raise ValueError("INVALID_REFERENCE:idempotency_collision")
                verified, integrity = self._verify_chain_in_snapshot(db, existing["action_id"], namespace=namespace)
                if integrity["verdict"] != "VALID":
                    raise ValueError("LEDGER_INTEGRITY:creation_replay_denied")
                stored_digest = json.loads(existing["payload_json"]).get("creation_request_digest")
                if stored_digest is None:
                    # Legacy creation events cannot prove the original request.
                    # Keep their records readable; do not silently replay them.
                    raise ValueError("LEDGER_INTEGRITY:legacy_creation_replay_unverified")
                if stored_digest != request_digest:
                    raise ValueError("INVALID_REFERENCE:idempotency_collision")
                return verified
            if db.execute("select 1 from evidence_actions where action_id=?", (action_id,)).fetchone():
                raise ValueError("LEDGER_INTEGRITY:missing_creation_event")
            encoded = canonical_bytes(envelope)
            envelope_digest = content_digest(encoded)["value"]
            db.execute("insert into evidence_actions values(?,?,?,?,?,?,?)",
                       (action_id, namespace, encoded.decode(), envelope_digest, 1, envelope["started_at"], envelope["started_at"]))
            self._append(db, action_id, idempotency_key or f"create:{action_id}", "ACTION_CREATED", envelope["started_at"], {"objective": objective,"envelope_digest":envelope_digest,"revision":1,
                            "creation_request_digest":request_digest})
        return envelope

    def _append(self, db: sqlite3.Connection, action_id: str, key: str, event_type: str,
                created_at: str, payload: Any) -> None:
        previous = db.execute("select event_digest from evidence_events where action_id=? order by sequence desc limit 1", (action_id,)).fetchone()
        previous_digest = previous[0] if previous else None
        event_id = _id("evt")
        protected = {"event_id": event_id, "idempotency_key": key, "action_id": action_id,
                     "event_type": event_type, "payload": payload, "previous_digest": previous_digest,
                     "created_at": created_at}
        db.execute("insert into evidence_events(event_id,idempotency_key,action_id,event_type,payload_json,previous_digest,event_digest,created_at) values(?,?,?,?,?,?,?,?)",
                   (event_id, key, action_id, event_type, canonical_bytes(payload).decode(), previous_digest,
                    content_digest(canonical_bytes(protected))["value"], created_at))

    def get(self, action_id: str, *, namespace: str) -> dict[str, Any]:
        with self._connect() as db:
            row = db.execute("select envelope_json from evidence_actions where action_id=? and namespace=?", (action_id, namespace)).fetchone()
        if row is None: raise KeyError("UNKNOWN_ACTION")
        return _read_bound_envelope(row["envelope_json"], action_id, namespace)

    def mutate(self, action_id: str, *, namespace: str, event_type: str, idempotency_key: str,
               apply: Any, request: dict[str, Any] | None = None) -> dict[str, Any]:
        request_digest = content_digest(canonical_bytes(request))["value"] if request is not None else None
        with self._lock, self._connect() as db:
            duplicate = self._idempotency_snapshot(db, idempotency_key)
            envelope, integrity = self._verify_chain_in_snapshot(db, action_id, namespace=namespace)
            if integrity["verdict"] != "VALID":
                raise ValueError("LEDGER_INTEGRITY:mutation_denied")
            if duplicate:
                if duplicate["action_id"] != action_id or duplicate["event_type"] != event_type:
                    raise ValueError("INVALID_REFERENCE:idempotency_collision")
                stored_digest = json.loads(duplicate["payload_json"]).get("mutation_request_digest")
                if request_digest is not None and stored_digest is None:
                    raise ValueError("LEDGER_INTEGRITY:legacy_mutation_replay_unverified")
                if stored_digest != request_digest:
                    raise ValueError("INVALID_REFERENCE:idempotency_collision")
                return envelope
            row = db.execute("select revision from evidence_actions where action_id=? and namespace=?", (action_id, namespace)).fetchone()
            if row is None: raise KeyError("UNKNOWN_ACTION")
            apply(envelope)
            if not _envelope_identity_matches(envelope, action_id, namespace):
                raise ValueError("LEDGER_INTEGRITY:envelope_identity")
            now = _now(); revision = row["revision"] + 1
            encoded = canonical_bytes(envelope)
            envelope_digest = content_digest(encoded)["value"]
            db.execute("update evidence_actions set envelope_json=?,envelope_digest=?,revision=?,updated_at=? where action_id=?",
                       (encoded.decode(), envelope_digest, revision, now, action_id))
            payload = {"revision": revision, "envelope_digest": envelope_digest}
            if request_digest is not None:
                payload["mutation_request_digest"] = request_digest
            self._append(db, action_id, idempotency_key, event_type, now, payload)
        return envelope

    def events(self, action_id: str, *, namespace: str) -> list[dict[str, Any]]:
        self.get(action_id, namespace=namespace)
        with self._connect() as db:
            return [dict(row) for row in db.execute("select * from evidence_events where action_id=? order by sequence", (action_id,))]

    def read_with_integrity(self, action_id: str, *, namespace: str):
        """Return the verified envelope and chain receipt from one read snapshot."""
        with self._lock, self._connect() as db:
            db.execute("begin")
            return self._verify_chain_in_snapshot(db, action_id, namespace=namespace)

    def verify_chain(self, action_id: str, *, namespace: str) -> dict[str, Any]:
        # Read the event chain and head from one SQLite snapshot. Separate
        # connections could observe opposite sides of a concurrent append.
        with self._lock, self._connect() as db:
            db.execute("begin")
            _, integrity = self._verify_chain_in_snapshot(db, action_id, namespace=namespace)
            return integrity

    def _verify_chain_in_snapshot(self, db: sqlite3.Connection, action_id: str, *, namespace: str) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        """Return the verified envelope and receipt from the caller's transaction."""
        action_row=db.execute("select envelope_json,envelope_digest,revision from evidence_actions where action_id=? and namespace=?",(action_id,namespace)).fetchone()
        if action_row is None: raise KeyError("UNKNOWN_ACTION")
        events=[dict(row) for row in db.execute("select * from evidence_events where action_id=? order by sequence",(action_id,))]
        previous = None; errors = []
        if not events or events[0]["event_type"] != "ACTION_CREATED":
            errors.append("LEDGER_INTEGRITY:missing_creation_event")
        final_payload = None
        for event in events:
            final_payload = None
            try:
                payload = json.loads(event["payload_json"])
                if not isinstance(payload, dict):
                    raise ValueError("event payload must be an object")
                protected = {"event_id": event["event_id"], "idempotency_key": event["idempotency_key"],
                             "action_id": event["action_id"], "event_type": event["event_type"],
                             "payload": payload, "previous_digest": event["previous_digest"], "created_at": event["created_at"]}
                digest = content_digest(canonical_bytes(protected))["value"]
                final_payload = payload
                if event["previous_digest"] != previous or event["event_digest"] != digest:
                    errors.append("LEDGER_INTEGRITY:" + event["event_id"])
            except (ValueError, TypeError, UnicodeError, RecursionError):
                errors.append("LEDGER_INTEGRITY:invalid_event_payload")
            previous = event["event_digest"]
        envelope = None
        try:
            raw = action_row["envelope_json"]
            envelope = json.loads(raw)
            if not isinstance(envelope, dict):
                raise ValueError("envelope must be an object")
            canonical_bytes(envelope)
            if not _envelope_identity_matches(envelope, action_id, namespace):
                errors.append("LEDGER_INTEGRITY:envelope_identity")
            actual = content_digest(raw.encode())["value"]
            if actual != action_row["envelope_digest"]:
                errors.append("LEDGER_INTEGRITY:envelope_digest")
        except (ValueError, TypeError, UnicodeError, RecursionError):
            errors.append("LEDGER_INTEGRITY:invalid_envelope_payload")
        if events:
            if final_payload is None or final_payload.get("envelope_digest")!=action_row["envelope_digest"] or final_payload.get("revision")!=action_row["revision"]:
                errors.append("LEDGER_INTEGRITY:envelope_head_binding")
        integrity = {"verdict": "VALID" if not errors else "INVALID", "errors": errors, "events": len(events), "head": previous}
        return (None if errors else envelope), integrity

    def query(self, *, namespace: str, actor_id: str | None = None,
              verification_state: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as db:
            rows = db.execute("select action_id,envelope_json from evidence_actions where namespace=? order by created_at", (namespace,)).fetchall()
        values = [_read_bound_envelope(row["envelope_json"], row["action_id"], namespace) for row in rows]
        if actor_id: values = [item for item in values if item["actor"]["id"] == actor_id]
        if verification_state: values = [item for item in values if item["verification"]["state"] == verification_state]
        return values


class EvidenceAction:
    """Small reference SDK facade around EvidenceLedger."""
    def __init__(self, ledger: EvidenceLedger, namespace: str, envelope: dict[str, Any]):
        self.ledger, self.namespace, self.envelope = ledger, namespace, envelope

    @property
    def action_id(self) -> str: return self.envelope["action_id"]

    def _change(self, event: str, key: str, fn: Any, request: dict[str, Any]) -> dict[str, Any]:
        self.envelope = self.ledger.mutate(self.action_id, namespace=self.namespace, event_type=event,
                                           idempotency_key=key, apply=fn, request=request)
        return self.envelope

    def _record_id(self, prefix: str, key: str) -> str:
        # Replay must return the same durable identity, even after reopening.
        name = canonical_bytes([self.action_id, prefix, key]).decode("utf-8")
        return f"{prefix}_{uuid.uuid5(uuid.NAMESPACE_URL, name)}"

    @staticmethod
    def _append_evidence(envelope, collection, identifier, record):
        if not _nonblank_text(identifier):
            raise ValueError("INVALID_SCHEMA:evidence_identifier")
        if (any(item["observation_id"] == identifier for item in envelope["observations"])
                or any(item["artifact_id"] == identifier for item in envelope["artifacts"])):
            raise ValueError("INVALID_SCHEMA:duplicate_evidence_identifier")
        envelope[collection].append(record)

    def invoke(self, *, tool_ref: str, idempotency_key: str) -> dict[str, Any]:
        def apply(e): e.update(status="INVOKED"); e["provenance"]["tool_ref"] = tool_ref
        return self._change("ACTION_INVOKED", idempotency_key, apply, {"tool_ref": tool_ref})

    def claim(self, text: str, *, state: str = "INFERRED", evidence_refs: list[str] | None = None,
              claim_id: str | None = None, idempotency_key: str) -> str:
        if state not in CLAIM_STATES: raise ValueError("INVALID_SCHEMA:claim_state")
        claim_id = claim_id or self._record_id("clm", idempotency_key)
        request = {"claim_id": claim_id, "text": text, "state": state, "evidence_refs": evidence_refs or []}
        self._change("CLAIM_RECORDED", idempotency_key,
                     lambda e: e["claims"].append({**request, "created_at": _now()}), request)
        return claim_id

    def observe(self, source: str, value: Any, *, verification_ref: dict[str, Any] | None = None,
                observation_id: str | None = None, idempotency_key: str) -> str:
        observation_id = observation_id or self._record_id("obs", idempotency_key)
        request = {"observation_id": observation_id, "source": source, "value": value,
                   "verification_ref": verification_ref}
        self._change("OBSERVATION_RECORDED", idempotency_key,
                     lambda e: self._append_evidence(e, "observations", observation_id,
                                                     {**request, "observed_at": _now()}), request)
        return observation_id

    def effect(self, description: str, *, state: str, observation_refs: list[str],
               effect_id: str | None = None, idempotency_key: str) -> str:
        effect_id = effect_id or self._record_id("eff", idempotency_key)
        request = {"effect_id": effect_id, "description": description, "state": state,
                   "observation_refs": observation_refs}
        self._change("EFFECT_RECORDED", idempotency_key,
                     lambda e: e["effects"].append({**request, "recorded_at": _now()}), request)
        return effect_id

    def attach(self, path: str | Path, *, artifact_id: str | None = None,
               idempotency_key: str) -> str:
        path = Path(path); raw = path.read_bytes(); artifact_id = artifact_id or self._record_id("art", idempotency_key)
        request = {"artifact_id": artifact_id, "name": path.name, "media_type": mimetypes.guess_type(path.name)[0] or "application/octet-stream",
                   "bytes": len(raw), "digest": content_digest(raw), "action_id": self.action_id,
                   "availability": "HOST_MANAGED"}
        self._change("ARTIFACT_ATTACHED", idempotency_key,
                     lambda e: self._append_evidence(e, "artifacts", artifact_id,
                                                     {**request, "created_at": _now()}), request)
        return artifact_id

    def verify(self, state: str, evidence_refs: list[str], *, idempotency_key: str) -> dict[str, Any]:
        if state not in VERIFICATION_STATES: raise ValueError("INVALID_SCHEMA:verification_state")
        if state=="VERIFIED" and not evidence_refs: raise ValueError("INVALID_REFERENCE:verified_without_evidence")
        def apply(e):
            available = {item["observation_id"] for item in e["observations"]} | {item["artifact_id"] for item in e["artifacts"]}
            if any(ref not in available for ref in evidence_refs):
                raise ValueError("INVALID_REFERENCE:verification_evidence")
            e["verification"] = {"state": state, "evidence": list(evidence_refs)}
            e["status"] = "COMPLETED" if state in {"VERIFIED", "PARTIAL", "UNVERIFIED", "CONTRADICTED"} else "FAILED"
            e["completed_at"] = _now()
        return self._change("VERIFICATION_RECORDED", idempotency_key, apply,
                            {"state": state, "evidence": list(evidence_refs)})

    def relate(self, relation: str, record_id: str, *, reason: str, idempotency_key: str) -> dict[str, Any]:
        if relation not in RELATIONS: raise ValueError("INVALID_SUPERSESSION")
        request = {"type": relation, "record_id": record_id, "reason": reason}
        return self._change("RELATION_RECORDED", idempotency_key,
                            lambda e: e["relations"].append({**request, "created_at": _now()}), request)

    def receipt(self, *, observation_verifier=None) -> dict[str, Any]:
        return make_receipt(self.envelope, observation_verifier=observation_verifier)


@contextmanager
def action(ledger: EvidenceLedger, *, namespace: str, objective: str, actor: dict[str, str],
           authority: dict[str, str], idempotency_key: str) -> Iterator[EvidenceAction]:
    envelope = ledger.create(namespace=namespace, objective=objective, actor=actor, authority=authority,
                             idempotency_key=idempotency_key)
    yield EvidenceAction(ledger, namespace, envelope)
