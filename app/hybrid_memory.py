"""Hybrid governed memory retrieval.

Lexical retrieval remains canonical and inspectable. Optional Ollama embeddings
add semantic recall without changing memory authority or persistence contracts.
"""
from __future__ import annotations

import json
import hashlib
import os
import sqlite3
import sys
import urllib.request
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from .memory import MemoryStore, embedding_cosine, validate_embedding_vector
from .settings import SETTINGS, PrimeSettings

# Request-local reuse only; bound retained payload even for large corpora.
_VECTOR_REUSE_BYTES = 8 * 1024 * 1024
_VectorSnapshot = dict[tuple[str, str, str], tuple[tuple[Any, Any, Any], list[float]]]


class HybridMemory:
    def __init__(self, store: MemoryStore | None = None, settings: PrimeSettings | None = None):
        self.store = store or MemoryStore()
        self.settings = settings or SETTINGS
        self.ollama_url = self.settings.ollama_base_url
        self.embedding_model = self.settings.embedding_model
        self.index_batch = max(1, min(256, int(os.getenv("ORQEVIA_EMBED_INDEX_BATCH", "64"))))
        self.last_status: dict[str, Any] = {"mode": "not_run", "degraded": False, "reason": None}
        with closing(self.store.connect()) as db, db:
            db.execute("""create table if not exists memory_embeddings(
                memory_kind text not null, memory_key text not null, model text not null,
                content_hash text not null, vector_json text not null, dimensions integer not null,
                updated_at text not null, primary key(memory_kind,memory_key,model))""")
            db.execute("""create table if not exists memory_embedding_cursor(
                model text primary key, memory_kind text not null, memory_key text not null)""")

    def _embed(self, text: str) -> list[float]:
        from .direct_stream import offqueue_embedding

        return offqueue_embedding(text, self.embedding_model, self.ollama_url,
                                  settings=self.settings, timeout=15,
                                  opener=urllib.request.urlopen, validate=self._validate_vector,
                                  allow_empty=True)

    _validate_vector = staticmethod(validate_embedding_vector)
    _cosine = staticmethod(embedding_cosine)

    @staticmethod
    def _text(item: dict[str, Any]) -> str:
        return f"{item.get('memory_kind','')} {item.get('memory_key','')} {json.dumps(item.get('value'), sort_keys=True)}"

    @staticmethod
    def _hash(text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _stored_vectors(self, candidates: list[dict[str, Any]] | None = None, *,
                        include_vectors: bool = True,
                        capture: _VectorSnapshot | None = None,
                        reuse: _VectorSnapshot | None = None) -> dict[tuple[str, str], tuple[str, list[float]]]:
        # Keep SQL reads and JSON decoding within the same durable candidate bound.
        if candidates is None:
            candidates = self.store.all_durable(limit=2000)
        keys = list(dict.fromkeys((item["memory_kind"], item["memory_key"]) for item in candidates))
        stored = {}
        remaining = _VECTOR_REUSE_BYTES
        model = self.embedding_model
        if not keys:
            return stored
        with closing(self.store.connect()) as db, db:
            db.execute("BEGIN")
            # 400 identity pairs plus model stay below SQLite's historical
            # 999-variable limit. Drive indexed lookups from the requested keys.
            for offset in range(0, len(keys), 400):
                batch = keys[offset:offset + 400]
                placeholders = ",".join("(?,?)" for _ in batch)
                args = [part for key in batch for part in key]
                rows = db.execute(
                    f"WITH wanted(kind,key) AS (VALUES {placeholders}) "
                    "SELECT e.memory_kind,e.memory_key,e.content_hash,e.vector_json,e.dimensions "
                    "FROM wanted CROSS JOIN memory_embeddings AS e "
                    "ON e.memory_kind=wanted.kind AND e.memory_key=wanted.key AND e.model=?",
                    (*args, model),
                )
                for row in rows:
                    key = (row["memory_kind"], row["memory_key"])
                    identity = (model, *key)
                    raw = (row["content_hash"], row["vector_json"], row["dimensions"])
                    previous = reuse.pop(identity, None) if reuse is not None else None
                    if previous is not None and previous[0] == raw:
                        stored[key] = (raw[0], previous[1] if include_vectors else [])
                        continue
                    try:
                        vector = self._validate_vector(json.loads(raw[1]))
                        if raw[2] != len(vector):
                            continue
                    except (ValueError, TypeError, OverflowError, RecursionError):
                        continue
                    stored[key] = (raw[0], vector if include_vectors else [])
                    if capture is not None and remaining > 0:
                        # Include retained JSON, list and float objects, plus
                        # conservative key/entry overhead. Oversize rows fall
                        # back to the original validation path.
                        size = (sum(sys.getsizeof(x) for x in (*raw, *identity))
                                + sys.getsizeof(vector) + len(vector) * sys.getsizeof(0.0) + 512)
                        if size <= remaining:
                            capture[identity] = (raw, vector)
                            remaining -= size
        return stored

    def index_pending(self, *, limit: int | None = None, _capture: _VectorSnapshot | None = None) -> dict[str, Any]:
        candidates = self.store.all_durable(limit=2000)
        # Index scheduling needs validated content identities, not every
        # decoded vector. Retain only the bounded foreground snapshot.
        stored = self._stored_vectors(candidates, include_vectors=False, capture=_capture)
        pending = []
        for item in candidates:
            text = self._text(item); key = (item["memory_kind"], item["memory_key"]); digest = self._hash(text)
            if key not in stored or stored[key][0] != digest:
                pending.append((item, text, digest))
        del stored
        # Rotate across pending identities rather than retrying the same failed
        # record indefinitely. Commit the selection before doing network I/O.
        pending.sort(key=lambda row: (row[0]["memory_kind"], row[0]["memory_key"]))
        selected = []
        if pending:
            with closing(self.store.connect()) as db, db:
                db.execute("BEGIN IMMEDIATE")
                cursor = db.execute(
                    "select memory_kind,memory_key from memory_embedding_cursor where model=?",
                    (self.embedding_model,),
                ).fetchone()
                previous = tuple(cursor) if cursor else ("", "")
                split = next(
                    (i for i, row in enumerate(pending)
                     if (row[0]["memory_kind"], row[0]["memory_key"]) > previous),
                    len(pending),
                )
                selected = (pending[split:] + pending[:split])[: max(1, min(limit or self.index_batch, 256))]
                last = selected[-1][0]
                db.execute(
                    """insert into memory_embedding_cursor values(?,?,?)
                    on conflict(model) do update set memory_kind=excluded.memory_kind,memory_key=excluded.memory_key""",
                    (self.embedding_model, last["memory_kind"], last["memory_key"]),
                )
        indexed, failed, changed = 0, 0, 0
        repair_error = None
        for item, text, digest in selected:
            try:
                vector = self._validate_vector(self._embed(text))
                with closing(self.store.connect()) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    current = db.execute(
                        "select value_json from durable_memory where memory_kind=? and memory_key=?",
                        (item["memory_kind"], item["memory_key"]),
                    ).fetchone()
                    if current is None or self._hash(self._text({
                        **item, "value": json.loads(current["value_json"]),
                    })) != digest:
                        changed += 1
                        continue
                    db.execute("""insert into memory_embeddings(memory_kind,memory_key,model,content_hash,vector_json,dimensions,updated_at)
                        values(?,?,?,?,?,?,?) on conflict(memory_kind,memory_key,model) do update set
                        content_hash=excluded.content_hash,vector_json=excluded.vector_json,dimensions=excluded.dimensions,updated_at=excluded.updated_at""",
                        (item["memory_kind"], item["memory_key"], self.embedding_model, digest, json.dumps(vector), len(vector), datetime.now(timezone.utc).isoformat()))
                indexed += 1
            except Exception as exc:
                failed += 1
                repair_error = type(exc).__name__
        return {
            "indexed": indexed, "pending": max(0, len(pending) - indexed), "model": self.embedding_model,
            "failed": failed, "changed_during_repair": changed, "repair_error": repair_error,
            "examined": len(selected),
        }

    def prune_orphaned_embeddings(self, *, limit: int = 256, after_rowid: int = 0) -> dict[str, Any]:
        """Explicit bounded maintenance; remove derived rows only, not source data.

        One page of rowids is examined inside the same write transaction as
        deletion. Cursor is advisory; repeat a sweep from zero after concurrent
        changes. This does not securely erase pages, backups or durable memory.
        """
        if (type(limit) is not int or not 1 <= limit <= 256
                or type(after_rowid) is not int or not 0 <= after_rowid <= 2**63 - 1):
            raise ValueError("orphan cleanup requires a bounded batch and cursor")
        with closing(self.store.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            page = [row[0] for row in db.execute(
                "SELECT rowid FROM memory_embeddings WHERE rowid>? ORDER BY rowid LIMIT ?",
                (after_rowid, limit),
            )]
            removed = 0
            if page:
                placeholders = ",".join("?" for _ in page)
                removed = db.execute(
                    f"""DELETE FROM memory_embeddings AS e WHERE rowid IN ({placeholders})
                        AND NOT EXISTS (
                            SELECT 1 FROM durable_memory d
                            WHERE d.memory_kind=e.memory_kind AND d.memory_key=e.memory_key
                        )""", page,
                ).rowcount
        return {"removed": removed, "examined": len(page), "next_after_rowid": page[-1] if len(page) == limit else None,
                "scope": "derived_orphans_only"}

    def search(self, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
        lexical = self.store.search(query, limit=max(limit * 3, 20))
        try:
            # Preserve incremental index recovery, but keep a foreground search
            # to at most one repair inference and one query inference.
            indexing = {"indexed": 0, "pending": None, "model": self.embedding_model}
            repair_error = None
            snapshot: _VectorSnapshot = {}
            try:
                indexing = self.index_pending(limit=1, _capture=snapshot)
                repair_error = indexing.get("repair_error")
            except Exception as exc:
                repair_error = type(exc).__name__
            candidates = self.store.all_durable(limit=2000)
            # Always re-read current durable rows and vector rows after repair.
            # Reuse validation only when model, identity and exact raw fields
            # are unchanged; no cache survives this search.
            stored = self._stored_vectors(candidates, reuse=snapshot)
            snapshot.clear()
            usable = False
            for item in candidates:
                key = (item["memory_kind"], item["memory_key"])
                if key in stored and stored[key][0] == self._hash(self._text(item)):
                    usable = True
                    break
            qv = []
            query_error = None
            if usable:
                try:
                    qv = self._validate_vector(self._embed(query))
                except Exception as exc:
                    query_error = type(exc).__name__
            lexical_by_key = {(x["memory_kind"], x["memory_key"]): x for x in lexical}
            reranked = []
            unavailable = 0
            compatible_count = 0
            for item in candidates:
                key = (item["memory_kind"], item["memory_key"])
                digest, vector = stored.get(key, ("", []))
                lexical_item = lexical_by_key.get(key)
                comparable_vector = bool(qv) and len(vector) == len(qv)
                # Without either a compatible-size vector or lexical evidence,
                # the content digest cannot contribute to retrieval.
                current_hash = (
                    self._hash(self._text(item)) if comparable_vector or lexical_item is not None else None
                )
                # Only the exact current SQL content can supply semantic evidence.
                # Unindexed, changed, corrupt or dimension-mismatched records
                # remain eligible for deterministic lexical retrieval.
                compatible = comparable_vector and digest == current_hash
                if not compatible:
                    unavailable += 1
                else:
                    compatible_count += 1
                semantic = self._cosine(qv, vector) if compatible else 0.0
                lexical_score = (
                    float(lexical_item.get("retrieval_score") or 0.0)
                    if lexical_item is not None and self._hash(self._text(lexical_item)) == current_hash
                    else 0.0
                )
                confidence = float(item.get("confidence") or 0.0)
                score = (0.55 * semantic) + (0.30 * min(lexical_score / 5.0, 1.0)) + (0.15 * confidence)
                if semantic > 0 or lexical_score > 0:
                    reranked.append((score, {**item, "retrieval_score": lexical_score, "semantic_score": round(semantic, 4), "hybrid_score": round(score, 4), "retrieval_mode": "persistent_hybrid" if compatible else "lexical_fallback"}))
            reranked.sort(key=lambda pair: pair[0], reverse=True)
            self.last_status = {
                "mode": "persistent_hybrid" if compatible_count else "lexical_fallback",
                "degraded": bool(unavailable or repair_error or query_error),
                "reason": query_error or repair_error or ("content_or_vector_unavailable" if unavailable else None),
                **indexing, "indexed_vectors": len(stored), "unavailable_vectors": unavailable,
                "compatible_vectors": compatible_count, "foreground_repair_limit": 1,
                "query_inference_attempted": usable,
            }
            return [item for _, item in reranked[:limit]]
        except Exception as exc:
            self.last_status = {"mode": "lexical_fallback", "degraded": True, "reason": type(exc).__name__, "model": self.embedding_model}
            return [{**item, "retrieval_mode": "lexical_fallback"} for item in lexical[:limit]]
