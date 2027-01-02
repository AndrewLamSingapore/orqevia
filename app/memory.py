"""ORQEVIA cognitive memory.

Operational telemetry does not belong here. This store accepts notable episodes
and promotes only explicitly durable, keyed items into update-in-place memory.
"""
from __future__ import annotations

import heapq
import json
import math
import os
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

MEMORY_POLICIES = {
    "working": {"persistence": "request", "retention": "request_lifetime", "authority": "runtime", "auto_promote": False},
    "episodic": {"persistence": "episodic_memory", "retention": "until_reviewed", "authority": "orqevia", "auto_promote": True},
    "semantic": {"persistence": "durable_memory", "retention": "until_superseded", "authority": "orqevia", "auto_promote": True},
    "procedural": {"persistence": "durable_memory", "retention": "versioned_until_retired", "authority": "owner_or_verified_policy", "auto_promote": False},
    "protected": {"persistence": "durable_memory", "retention": "owner_controlled", "authority": "owner_only", "auto_promote": False},
}
# Legacy kinds remain readable and are treated as semantic records during migration.
DURABLE_KINDS = {"semantic", "procedural", "protected", "preference", "entity", "project", "decision", "task"}
TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_-]{2,}")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _tokens(text: str) -> set[str]:
    return set(TOKEN_RE.findall((text or "").lower()))


def validate_embedding_vector(value: Any) -> list[float]:
    """Reject malformed, nonfinite or zero-norm memory vectors."""
    if type(value) is not list or not value or any(type(x) not in (int, float) for x in value):
        raise ValueError("invalid embedding vector")
    vector = [float(x) for x in value]
    norm = math.hypot(*vector)
    if not math.isfinite(norm) or norm <= 0:
        raise ValueError("nonfinite or zero embedding vector")
    return vector


def embedding_cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    na, nb = math.hypot(*a), math.hypot(*b)
    if not (math.isfinite(na) and math.isfinite(nb) and na > 0 and nb > 0):
        return 0.0
    return max(-1.0, min(1.0, math.fsum((x / na) * (y / nb) for x, y in zip(a, b))))


def embedding_cosine_to_unit_query(unit_query: tuple[float, ...], vector: list[float]) -> float:
    """Score a validated request-local unit query against one current vector.

    The query normalization is invariant across candidates. Keep the same
    hypot/fsum formula, vector norm check, dimensionality and clipping.
    """
    if not unit_query or len(unit_query) != len(vector):
        return 0.0
    norm = math.hypot(*vector)
    if not math.isfinite(norm) or norm <= 0:
        return 0.0
    return max(-1.0, min(1.0, math.fsum(x * (y / norm) for x, y in zip(unit_query, vector))))


class MemoryStore:
    def __init__(self, path: str | None = None):
        data_dir = os.getenv("ORQEVIA_DATA_DIR", "/data").strip() or "/data"
        self.path = path or os.getenv("ORQEVIA_MEMORY_DB") or str(Path(data_dir) / "orqevia-memory.db")
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def _init(self) -> None:
        with closing(self.connect()) as db, db:
            db.executescript("""
            create table if not exists episodic_memory (
              episode_id text primary key,
              event_type text not null,
              content_json text not null,
              source text not null,
              salience real not null default 0,
              durable_kind text,
              durable_key text,
              status text not null default 'RAW',
              created_at text not null,
              promoted_at text
            );
            create index if not exists episodic_status_idx on episodic_memory(status, created_at);
            create table if not exists durable_memory (
              memory_kind text not null,
              memory_key text not null,
              value_json text not null,
              source_episode_id text,
              confidence real not null default 1,
              updated_at text not null,
              primary key(memory_kind, memory_key)
            );
            create table if not exists staged_project_decisions (
              run_id text primary key,
              value_json text not null,
              staged_at text not null
            );
            """)

    @staticmethod
    def policy_manifest() -> dict[str, dict[str, Any]]:
        return {name: dict(policy) for name, policy in MEMORY_POLICIES.items()}

    def record_episode(self, *, event_type: str, content: Mapping[str, Any], source: str,
                       salience: float = 0.0, durable_kind: str | None = None,
                       durable_key: str | None = None, episode_id: str | None = None) -> dict[str, Any]:
        kind = durable_kind.strip().lower() if durable_kind else None
        if kind and kind not in DURABLE_KINDS:
            raise ValueError(f"unsupported durable memory kind: {kind}")
        if bool(kind) != bool(durable_key and durable_key.strip()):
            raise ValueError("durable_kind and durable_key must be supplied together")
        if kind in {"procedural", "protected"}:
            raise ValueError(f"{kind} memory requires an explicit owner-authorized write path")
        episode_id = str(uuid.uuid4()) if episode_id is None else str(uuid.UUID(episode_id))
        row = {
            "episode_id": episode_id,
            "event_type": event_type.strip(),
            "content_json": json.dumps(dict(content), sort_keys=True),
            "source": source.strip(),
            "salience": max(0.0, min(float(salience), 1.0)),
            "durable_kind": kind,
            "durable_key": durable_key.strip() if durable_key else None,
            "status": "RAW",
            "created_at": now(),
        }
        if not row["event_type"] or not row["source"]:
            raise ValueError("event_type and source are required")
        with closing(self.connect()) as db, db:
            db.execute("insert into episodic_memory(episode_id,event_type,content_json,source,salience,durable_kind,durable_key,status,created_at) values(:episode_id,:event_type,:content_json,:source,:salience,:durable_kind,:durable_key,:status,:created_at) on conflict(episode_id) do nothing", row)
            stored = dict(db.execute("select * from episodic_memory where episode_id=?", (episode_id,)).fetchone())
            identity_fields = ("event_type", "content_json", "source", "salience", "durable_kind", "durable_key")
            if any(stored[key] != row[key] for key in identity_fields):
                raise ValueError("episode_id already exists with different canonical content")
        return {**stored, "content": dict(content)}

    def consolidate(self, *, minimum_salience: float = 0.6, limit: int = 100) -> dict[str, int]:
        """Promote explicitly keyed episodes; never infer durable facts from raw logs."""
        with closing(self.connect()) as db, db:
            rows = db.execute(
                "select * from episodic_memory where status='RAW' and durable_kind is not null and durable_key is not null and salience>=? order by created_at asc limit ?",
                (max(0.0, min(float(minimum_salience), 1.0)), max(1, min(int(limit), 500))),
            ).fetchall()
            promoted = 0
            for row in rows:
                db.execute(
                    "insert into durable_memory(memory_kind,memory_key,value_json,source_episode_id,confidence,updated_at) values(?,?,?,?,?,?) on conflict(memory_kind,memory_key) do update set value_json=excluded.value_json,source_episode_id=excluded.source_episode_id,confidence=excluded.confidence,updated_at=excluded.updated_at",
                    (row["durable_kind"], row["durable_key"], row["content_json"], row["episode_id"], row["salience"], now()),
                )
                db.execute("update episodic_memory set status='PROMOTED',promoted_at=? where episode_id=?", (now(), row["episode_id"]))
                promoted += 1
        return {"promoted": promoted, "examined": len(rows)}

    def stage_project_decision(self, run_id: str, value: Mapping[str, Any]) -> dict[str, Any]:
        """Keep provisional project decisions outside searchable durable memory."""
        if str(uuid.UUID(run_id)) != run_id or value.get("run_id") != run_id:
            raise ValueError("project decision run identity mismatch")
        encoded = json.dumps(dict(value), sort_keys=True, allow_nan=False)
        with closing(self.connect()) as db, db:
            db.execute(
                "insert into staged_project_decisions(run_id,value_json,staged_at) values(?,?,?) on conflict(run_id) do nothing",
                (run_id, encoded, now()),
            )
            row = db.execute("select * from staged_project_decisions where run_id=?", (run_id,)).fetchone()
            if row["value_json"] != encoded:
                raise ValueError("staged decision differs from existing run evidence")
            return {"run_id": run_id, "record": json.loads(row["value_json"]), "staged_at": row["staged_at"]}

    def get_staged_project_decision(self, run_id: str) -> dict[str, Any] | None:
        with closing(self.connect()) as db, db:
            row = db.execute("select * from staged_project_decisions where run_id=?", (run_id,)).fetchone()
        return {"run_id": run_id, "record": json.loads(row["value_json"]), "staged_at": row["staged_at"]} if row else None

    def promote_project_decision(self, run_id: str, expected: Mapping[str, Any]) -> dict[str, Any]:
        """Publish an independently checked staged decision to its immutable run key."""
        if str(uuid.UUID(run_id)) != run_id or expected.get("run_id") != run_id:
            raise ValueError("project decision run identity mismatch")
        project = expected.get("project_id")
        if not isinstance(project, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{1,63}", project):
            raise ValueError("invalid project decision identity")
        key = f"project.{project}.run.{run_id}.decision"
        encoded = json.dumps(dict(expected), sort_keys=True, allow_nan=False)
        payload = json.dumps({
            "record": dict(expected),
            "governance": {"class": "semantic", "retention": MEMORY_POLICIES["semantic"]["retention"],
                           "authority": MEMORY_POLICIES["semantic"]["authority"], "written_by": "owner",
                           "qualification": "different_backend_process_readback"},
        }, sort_keys=True)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            staged = db.execute("select value_json from staged_project_decisions where run_id=?", (run_id,)).fetchone()
            if staged is None or staged["value_json"] != encoded:
                raise ValueError("staged decision verification mismatch")
            db.execute(
                "insert into durable_memory(memory_kind,memory_key,value_json,confidence,updated_at) values('semantic',?,?,1.0,?) on conflict(memory_kind,memory_key) do nothing",
                (key, payload, now()),
            )
            row = db.execute("select * from durable_memory where memory_kind='semantic' and memory_key=?", (key,)).fetchone()
            if row["value_json"] != payload:
                raise ValueError("qualified decision conflicts with existing run evidence")
            result = dict(row)
            result["value"] = json.loads(result.pop("value_json"))
            return result

    def put_governed(self, *, memory_class: str, key: str, value: Mapping[str, Any],
                     authority: str, source_episode_id: str | None = None,
                     confidence: float = 1.0) -> dict[str, Any]:
        """Write an explicitly governed durable record; protected/procedural writes require owner authority."""
        memory_class = memory_class.strip().lower()
        if memory_class not in {"semantic", "procedural", "protected"}:
            raise ValueError("governed memory class must be semantic, procedural, or protected")
        required = MEMORY_POLICIES[memory_class]["authority"]
        if memory_class in {"procedural", "protected"} and authority != "owner":
            raise PermissionError(f"{memory_class} memory requires owner authority")
        if not key.strip():
            raise ValueError("memory key is required")
        payload = {"record": dict(value), "governance": {"class": memory_class, "retention": MEMORY_POLICIES[memory_class]["retention"], "authority": required, "written_by": authority}}
        with closing(self.connect()) as db, db:
            db.execute(
                "insert into durable_memory(memory_kind,memory_key,value_json,source_episode_id,confidence,updated_at) values(?,?,?,?,?,?) on conflict(memory_kind,memory_key) do update set value_json=excluded.value_json,source_episode_id=excluded.source_episode_id,confidence=excluded.confidence,updated_at=excluded.updated_at",
                (memory_class, key.strip(), json.dumps(payload, sort_keys=True), source_episode_id, max(0.0, min(float(confidence), 1.0)), now()),
            )
        return self.get(memory_class, key.strip()) or {}

    def get(self, kind: str, key: str) -> dict[str, Any] | None:
        with closing(self.connect()) as db, db:
            row = db.execute("select * from durable_memory where memory_kind=? and memory_key=?", (kind, key)).fetchone()
        if not row:
            return None
        result = dict(row)
        result["value"] = json.loads(result.pop("value_json"))
        return result

    def search(self, query: str, *, kinds: set[str] | None = None, limit: int = 10) -> list[dict[str, Any]]:
        """Deterministic lexical retrieval with confidence/recency preserved.

        This is intentionally simple and inspectable. Embedding retrieval can be added
        later behind the same interface without changing the memory contract.
        """
        wanted = {kind.lower() for kind in kinds} if kinds else DURABLE_KINDS
        wanted &= DURABLE_KINDS
        if not wanted:
            return []
        q = _tokens(query)
        if not q:
            return []
        placeholders = ",".join("?" for _ in wanted)
        with closing(self.connect()) as db, db:
            rows = db.execute(
                f"select * from durable_memory where memory_kind in ({placeholders}) order by updated_at desc limit 500",
                tuple(sorted(wanted)),
            ).fetchall()
        def matches():
            for row in rows:
                item = dict(row)
                value = json.loads(item.pop("value_json"))
                haystack = f"{item['memory_kind']} {item['memory_key']} {json.dumps(value, sort_keys=True)}"
                overlap = len(q & _tokens(haystack))
                if not overlap:
                    continue
                score = overlap + float(item.get("confidence") or 0)
                yield score, {**item, "value": value, "retrieval_score": round(score, 4)}

        # nlargest preserves stable tie ordering while retaining only the
        # requested number of decoded matches, rather than all 500 candidates.
        ranked = heapq.nlargest(max(1, min(limit, 50)), matches(), key=lambda pair: (pair[0], pair[1]["updated_at"]))
        return [item for _, item in ranked]

    def all_durable(self, *, kinds: set[str] | None = None, limit: int = 500) -> list[dict[str, Any]]:
        """Return bounded durable candidates for the persistent semantic index."""
        wanted = {kind.lower() for kind in kinds} if kinds else DURABLE_KINDS
        wanted &= DURABLE_KINDS
        if not wanted:
            return []
        placeholders = ",".join("?" for _ in wanted)
        with closing(self.connect()) as db, db:
            rows = db.execute(
                f"select * from durable_memory where memory_kind in ({placeholders}) order by updated_at desc limit ?",
                (*sorted(wanted), max(1, min(int(limit), 2000))),
            ).fetchall()
        output = []
        for row in rows:
            item = dict(row)
            item["value"] = json.loads(item.pop("value_json"))
            output.append(item)
        return output

    def recent_episodes(self, limit: int = 50) -> list[dict[str, Any]]:
        with closing(self.connect()) as db, db:
            rows = db.execute("select * from episodic_memory order by created_at desc limit ?", (max(1, min(limit, 200)),)).fetchall()
        output = []
        for row in rows:
            item = dict(row)
            item["content"] = json.loads(item.pop("content_json"))
            output.append(item)
        return output
