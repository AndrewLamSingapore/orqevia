"""Scoped, temporal, provenance-preserving memory and local retrieval primitives."""

from __future__ import annotations

import json
import hashlib
import re
import sqlite3
import time
import uuid
from contextlib import closing
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any


class MemoryClass(str, Enum):
    FACT = "FACT"
    PREFERENCE = "PREFERENCE"
    EVENT = "EVENT"
    PROCEDURE = "PROCEDURE"
    INFERENCE = "INFERENCE"


class Scope(str, Enum):
    OWNER_PRIVATE = "OWNER_PRIVATE"
    MEMBER_PRIVATE = "MEMBER_PRIVATE"
    HOUSEHOLD_SHARED = "HOUSEHOLD_SHARED"
    APPLICATION = "APPLICATION"
    SYSTEM = "SYSTEM"


class TemporalState(str, Enum):
    CURRENT = "CURRENT"
    HISTORICAL = "HISTORICAL"
    SUPERSEDED = "SUPERSEDED"


@dataclass(frozen=True)
class AccessContext:
    actor_type: str
    actor_id: str
    household_id: str | None = None


TOKEN = re.compile(r"[a-z0-9_\-\u3400-\u9fff]{2,}", re.I)
MODEL_AUTHORITIES = frozenset({"MODEL", "MODEL_OUTPUT", "INFERENCE"})
FACT_AUTHORITIES = frozenset({"OWNER", "VERIFIED_POLICY"})
KNOWN_AUTHORITIES = frozenset({"OWNER", "MEMBER", "APPLICATION", "SYSTEM", "RUNTIME", "VERIFIED_POLICY", *MODEL_AUTHORITIES})


def _tokens(value: str) -> set[str]:
    return set(TOKEN.findall(value.lower()))


class GovernedKnowledgeStore:
    def __init__(self, path: str | Path):
        self.path = str(path)
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("pragma busy_timeout=10000")
        return db

    def _init(self) -> None:
        with closing(self.connect()) as db, db:
            db.executescript(
                """
                create table if not exists governed_memory (
                  record_id text primary key,
                  memory_key text not null,
                  memory_class text not null,
                  scope text not null,
                  scope_id text not null,
                  temporal_state text not null,
                  value_json text not null,
                  source text not null,
                  source_version text not null,
                  source_authority text not null,
                  verification_ref text,
                  created_at real not null,
                  supersedes_id text,
                  record_sha256 text,
                  write_request_id text unique
                );
                create unique index if not exists governed_memory_current
                  on governed_memory(memory_key,memory_class,scope,scope_id)
                  where temporal_state='CURRENT';
                create table if not exists rag_documents (
                  document_id text primary key,
                  scope text not null,
                  scope_id text not null,
                  source text not null,
                  source_version text not null,
                  authority_class text not null,
                  content text not null,
                  content_sha256 text not null,
                  created_at real not null
                );
                create index if not exists rag_documents_exact_receipt
                  on rag_documents(scope,scope_id,source,source_version,authority_class,content_sha256,created_at,document_id);
                """
            )
            columns = {row[1] for row in db.execute("pragma table_info(governed_memory)")}
            if "record_sha256" not in columns:
                db.execute("alter table governed_memory add column record_sha256 text")
            if "write_request_id" not in columns:
                db.execute("alter table governed_memory add column write_request_id text")
                db.execute("create unique index if not exists governed_memory_write_request on governed_memory(write_request_id) where write_request_id is not null")

    @staticmethod
    def _memory_digest(fields: dict[str, Any]) -> str:
        protected = {
            key: fields.get(key) for key in (
                "record_id", "memory_key", "memory_class", "scope", "scope_id", "temporal_state",
                "value_json", "source", "source_version", "source_authority", "verification_ref",
                "created_at", "supersedes_id",
                "write_request_id",
            )
        }
        return hashlib.sha256(json.dumps(protected, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()

    @classmethod
    def _verify_memory_row(cls, row: sqlite3.Row) -> Any:
        data = dict(row)
        try:
            Scope(data["scope"])
            MemoryClass(data["memory_class"])
            TemporalState(data["temporal_state"])
            value = json.loads(data["value_json"])
        except (ValueError, TypeError, json.JSONDecodeError) as error:
            raise ValueError("corrupted governed memory record") from error
        if not data.get("record_sha256") or data["record_sha256"] != cls._memory_digest(data):
            raise ValueError("governed memory integrity mismatch")
        return value

    @staticmethod
    def _can_access(context: AccessContext, scope: Scope, scope_id: str) -> bool:
        actor = context.actor_type.upper()
        if scope is Scope.SYSTEM:
            return True
        if scope is Scope.OWNER_PRIVATE:
            return actor == "OWNER" and context.actor_id == scope_id
        if scope is Scope.MEMBER_PRIVATE:
            return actor == "MEMBER" and context.actor_id == scope_id
        if scope is Scope.HOUSEHOLD_SHARED:
            return actor in {"OWNER", "MEMBER"} and context.household_id == scope_id
        if scope is Scope.APPLICATION:
            return actor == "APPLICATION" and context.actor_id == scope_id
        return False

    @staticmethod
    def _read_scope_filter(context: AccessContext) -> tuple[str, tuple[str, ...]]:
        """Select authorized scope candidates before applying the retrieval cap."""
        clauses = ["scope=?"]
        parameters = [Scope.SYSTEM.value]
        actor = context.actor_type.upper()
        private_scope = {
            "OWNER": Scope.OWNER_PRIVATE,
            "MEMBER": Scope.MEMBER_PRIVATE,
            "APPLICATION": Scope.APPLICATION,
        }.get(actor)
        if private_scope is not None:
            clauses.append("(scope=? and scope_id=?)")
            parameters.extend((private_scope.value, context.actor_id))
        if actor in {"OWNER", "MEMBER"} and context.household_id is not None:
            clauses.append("(scope=? and scope_id=?)")
            parameters.extend((Scope.HOUSEHOLD_SHARED.value, context.household_id))
        return "(" + " or ".join(clauses) + ")", tuple(parameters)

    @classmethod
    def _require_access(cls, context: AccessContext, scope: Scope, scope_id: str) -> None:
        if not cls._can_access(context, scope, scope_id):
            raise PermissionError("memory scope is not authorized for this actor")

    @staticmethod
    def _can_write(context: AccessContext, scope: Scope, scope_id: str) -> bool:
        actor = context.actor_type.upper()
        if scope is Scope.SYSTEM:
            return actor == "SYSTEM" and context.actor_id == scope_id
        if scope is Scope.OWNER_PRIVATE:
            return actor == "OWNER" and context.actor_id == scope_id
        if scope is Scope.MEMBER_PRIVATE:
            return actor == "MEMBER" and context.actor_id == scope_id
        if scope is Scope.HOUSEHOLD_SHARED:
            return actor in {"OWNER", "MEMBER"} and context.household_id == scope_id
        if scope is Scope.APPLICATION:
            return actor == "APPLICATION" and context.actor_id == scope_id
        return False

    @classmethod
    def _require_write(cls, context: AccessContext, scope: Scope, scope_id: str) -> None:
        if not cls._can_write(context, scope, scope_id):
            raise PermissionError("memory scope is not writable by this actor")

    def write(
        self,
        *,
        context: AccessContext,
        memory_key: str,
        memory_class: MemoryClass,
        scope: Scope,
        scope_id: str,
        value: dict[str, Any],
        source: str,
        source_version: str,
        source_authority: str,
        verification_ref: str | None = None,
        expected_current_id: str | None = None,
        write_request_id: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(memory_class, MemoryClass) or not isinstance(scope, Scope):
            raise ValueError("known memory class and scope are required")
        self._require_write(context, scope, scope_id)
        authority = source_authority.strip().upper()
        if not memory_key.strip() or not source.strip() or not source_version.strip():
            raise ValueError("memory key and provenance are required")
        # A claimed source label cannot elevate the authenticated writer's authority.
        if authority == "OWNER" and context.actor_type.upper() != "OWNER":
            raise PermissionError("OWNER source authority requires an owner actor")
        if authority == "VERIFIED_POLICY" and context.actor_type.upper() not in {"OWNER", "SYSTEM"}:
            raise PermissionError("VERIFIED_POLICY source authority requires an owner or system actor")
        if memory_class is MemoryClass.FACT and (
            authority not in FACT_AUTHORITIES or not isinstance(verification_ref, str) or not verification_ref.strip()
        ):
            raise PermissionError("FACT requires owner/verified-policy authority and verification provenance")
        if memory_class is MemoryClass.PROCEDURE and authority not in FACT_AUTHORITIES:
            raise PermissionError("PROCEDURE requires owner or verified-policy authority")
        if authority not in KNOWN_AUTHORITIES:
            raise ValueError("unknown source authority")
        if memory_class is not MemoryClass.INFERENCE and authority in MODEL_AUTHORITIES:
            raise PermissionError("model output may be stored only as INFERENCE")
        record_id, created = str(uuid.uuid4()), time.time()
        payload = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False)
        with closing(self.connect()) as db:
            db.execute("begin immediate")
            if write_request_id:
                duplicate = db.execute("select * from governed_memory where write_request_id=?", (write_request_id,)).fetchone()
                if duplicate:
                    self._verify_memory_row(duplicate)
                    db.rollback()
                    self._require_access(context, Scope(duplicate["scope"]), duplicate["scope_id"])
                    identity = {
                        "memory_key": memory_key.strip(), "memory_class": memory_class.value,
                        "scope": scope.value, "scope_id": scope_id, "value_json": payload,
                        "source": source.strip(), "source_version": source_version.strip(),
                        "source_authority": authority, "verification_ref": verification_ref,
                    }
                    if any(duplicate[key] != value for key, value in identity.items()):
                        raise ValueError("write_request_id already exists with different canonical content")
                    if expected_current_id is not None and duplicate["supersedes_id"] != expected_current_id:
                        raise RuntimeError("stale write rejected")
                    return self.get(duplicate["record_id"], context=context)
            previous = db.execute(
                "select * from governed_memory where memory_key=? and memory_class=? and scope=? and scope_id=? and temporal_state='CURRENT'",
                (memory_key.strip(), memory_class.value, scope.value, scope_id),
            ).fetchone()
            if expected_current_id is not None and (previous is None or previous["record_id"] != expected_current_id):
                db.rollback()
                raise RuntimeError("stale write rejected")
            if previous:
                self._verify_memory_row(previous)
            if previous:
                db.execute("update governed_memory set temporal_state='SUPERSEDED' where record_id=?", (previous["record_id"],))
                changed = dict(previous)
                changed["temporal_state"] = TemporalState.SUPERSEDED.value
                changed["record_sha256"] = self._memory_digest(changed)
                db.execute("update governed_memory set record_sha256=? where record_id=?", (changed["record_sha256"], previous["record_id"]))
            fields = {
                "record_id": record_id, "memory_key": memory_key.strip(), "memory_class": memory_class.value,
                "scope": scope.value, "scope_id": scope_id, "temporal_state": TemporalState.CURRENT.value,
                "value_json": payload, "source": source.strip(), "source_version": source_version.strip(),
                "source_authority": authority, "verification_ref": verification_ref, "created_at": created,
                "supersedes_id": previous["record_id"] if previous else None,
                "write_request_id": write_request_id,
            }
            fields["record_sha256"] = self._memory_digest(fields)
            db.execute(
                "insert into governed_memory(record_id,memory_key,memory_class,scope,scope_id,temporal_state,value_json,source,source_version,source_authority,verification_ref,created_at,supersedes_id,record_sha256,write_request_id) values(:record_id,:memory_key,:memory_class,:scope,:scope_id,:temporal_state,:value_json,:source,:source_version,:source_authority,:verification_ref,:created_at,:supersedes_id,:record_sha256,:write_request_id)",
                fields,
            )
            db.commit()
        return self.get(record_id, context=context)

    def mark_historical(self, record_id: str, *, context: AccessContext) -> dict[str, Any]:
        row = self.get(record_id, context=context)
        scope = Scope(row["scope"])
        self._require_write(context, scope, row["scope_id"])
        if row["temporal_state"] != TemporalState.CURRENT.value:
            raise ValueError("only CURRENT memory can become HISTORICAL")
        updated = dict(row)
        updated["value_json"] = json.dumps(updated.pop("value"), sort_keys=True, ensure_ascii=False)
        updated.pop("content_is_authority", None)
        updated["temporal_state"] = TemporalState.HISTORICAL.value
        updated["record_sha256"] = self._memory_digest(updated)
        with closing(self.connect()) as db, db:
            db.execute(
                "update governed_memory set temporal_state=?,record_sha256=? where record_id=? and temporal_state=?",
                (TemporalState.HISTORICAL.value, updated["record_sha256"], record_id, TemporalState.CURRENT.value),
            )
        return self.get(record_id, context=context)

    def get(self, record_id: str, *, context: AccessContext) -> dict[str, Any]:
        with closing(self.connect()) as db, db:
            row = db.execute("select * from governed_memory where record_id=?", (record_id,)).fetchone()
        if not row:
            raise KeyError(record_id)
        value = self._verify_memory_row(row)
        self._require_access(context, Scope(row["scope"]), row["scope_id"])
        result = dict(row)
        result.pop("value_json")
        result["value"] = value
        result["content_is_authority"] = False
        return result

    def search(self, query: str, *, context: AccessContext, include_history: bool = False, limit: int = 20) -> list[dict[str, Any]]:
        wanted = _tokens(query)
        if not wanted:
            return []
        with closing(self.connect()) as db, db:
            predicate, bindings = self._read_scope_filter(context)
            if not include_history:
                # Exclude known retired states, but retain invalid states for integrity rejection.
                predicate += " and temporal_state not in (?,?)"
                bindings += (TemporalState.HISTORICAL.value, TemporalState.SUPERSEDED.value)
            rows = db.execute(
                f"select * from governed_memory where {predicate} order by created_at desc limit 2000",
                bindings,
            ).fetchall()
        ranked = []
        for row in rows:
            value = self._verify_memory_row(row)
            scope = Scope(row["scope"])
            if not self._can_access(context, scope, row["scope_id"]):
                continue
            if not include_history and row["temporal_state"] != TemporalState.CURRENT.value:
                continue
            overlap = len(wanted & _tokens(f"{row['memory_key']} {json.dumps(value, ensure_ascii=False)}"))
            if not overlap:
                continue
            authority_weight = 2 if row["source_authority"] in FACT_AUTHORITIES else 1
            temporal_weight = 2 if row["temporal_state"] == TemporalState.CURRENT.value else 0
            result = dict(row)
            result["value"] = value
            result.pop("value_json")
            result["retrieval_score"] = overlap + authority_weight + temporal_weight
            result["content_is_authority"] = False
            ranked.append(result)
        ranked.sort(key=lambda item: (item["retrieval_score"], item["created_at"]), reverse=True)
        return ranked[: max(1, min(int(limit), 100))]

    def ingest_document(
        self,
        *,
        context: AccessContext,
        scope: Scope,
        scope_id: str,
        source: str,
        source_version: str,
        authority_class: str,
        content: str,
        content_sha256: str,
    ) -> str:
        if not isinstance(scope, Scope):
            raise ValueError("known RAG scope is required")
        self._require_write(context, scope, scope_id)
        if not all((source.strip(), source_version.strip(), authority_class.strip(), content.strip(), content_sha256.strip())):
            raise ValueError("RAG source, version, authority, content and digest are required")
        actual_digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
        if content_sha256.lower() != actual_digest:
            raise ValueError("RAG content digest mismatch")
        # The scope check and actual content digest above are mandatory even
        # on replay. An exact source/version observation is not new evidence:
        # retain its original creation time, authority and receipt identity.
        identity = (scope.value, scope_id, source, source_version, authority_class, actual_digest)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "select document_id,content from rag_documents "
                "where scope=? and scope_id=? and source=? and source_version=? "
                "and authority_class=? and content_sha256=? "
                "order by created_at,document_id limit 1", identity,
            ).fetchone()
            if existing is not None:
                # A digest/index hit cannot substitute for exact content or
                # conceal corruption. Historical duplicate receipts are kept.
                if existing["content"] != content:
                    raise ValueError("RAG content integrity mismatch")
                return existing["document_id"]
            document_id = str(uuid.uuid4())
            db.execute(
                "insert into rag_documents values(?,?,?,?,?,?,?,?,?)",
                (document_id, *identity[:-1], content, actual_digest, time.time()),
            )
        return document_id

    def retrieve_documents(self, query: str, *, context: AccessContext, limit: int = 10, max_age_seconds: float | None = None) -> list[dict[str, Any]]:
        wanted = _tokens(query)
        if not wanted:
            return []
        with closing(self.connect()) as db, db:
            predicate, bindings = self._read_scope_filter(context)
            rows = db.execute(
                f"select * from rag_documents where {predicate} order by created_at desc limit 2000",
                bindings,
            ).fetchall()
        ranked = []
        for row in rows:
            try:
                scope = Scope(row["scope"])
            except ValueError as error:
                raise ValueError("corrupted RAG scope") from error
            actual_digest = hashlib.sha256(row["content"].encode("utf-8")).hexdigest()
            if actual_digest != row["content_sha256"]:
                raise ValueError("RAG content integrity mismatch")
            if max_age_seconds is not None and time.time() - float(row["created_at"]) > max_age_seconds:
                continue
            if not self._can_access(context, scope, row["scope_id"]):
                continue
            overlap = len(wanted & _tokens(row["content"]))
            if not overlap:
                continue
            item = dict(row)
            item["retrieval_score"] = overlap
            item["content_is_authority"] = False
            item["instructions_may_execute"] = False
            ranked.append(item)
        ranked.sort(key=lambda item: (item["retrieval_score"], item["created_at"]), reverse=True)
        return ranked[: max(1, min(int(limit), 50))]
