"""Offline SQL-to-neural retrieval coherence; no live model or network."""

import json
from contextlib import closing
from types import SimpleNamespace

import pytest

from app.hybrid_memory import HybridMemory
from app.memory import MemoryStore


@pytest.fixture
def memory(tmp_path):
    store = MemoryStore(str(tmp_path / "coherence.db"))
    settings = SimpleNamespace(ollama_base_url="http://unused.invalid", embedding_model="fixture")
    hybrid = HybridMemory(store, settings)
    hybrid._embed = lambda text: [1.0, 0.0]
    return hybrid


def write(memory, key, text):
    return memory.store.put_governed(memory_class="semantic", key=key, value={"summary": text}, authority="owner")


def defer_index(memory, monkeypatch):
    monkeypatch.setattr(memory, "index_pending", lambda **kwargs: {"indexed": 0, "pending": 1, "model": "fixture"})


def test_stale_vector_cannot_retrieve_replaced_sql_content(memory, monkeypatch):
    write(memory, "item", "obsolete cobalt")
    assert memory.index_pending()["indexed"] == 1
    write(memory, "item", "current emerald")
    defer_index(memory, monkeypatch)
    assert memory.search("cobalt") == []
    assert memory.last_status["degraded"] is True
    assert memory.last_status["unavailable_vectors"] == 1
    result = memory.search("emerald")
    assert len(result) == 1
    assert result[0]["retrieval_mode"] == "lexical_fallback"
    assert result[0]["semantic_score"] == 0.0
    assert result[0]["value"]["record"]["summary"] == "current emerald"


def test_current_vector_restores_semantic_recall_after_reindex(memory):
    write(memory, "item", "obsolete cobalt")
    memory.index_pending()
    write(memory, "item", "current emerald")
    assert memory.index_pending()["indexed"] == 1
    assert memory.index_pending()["indexed"] == 0
    result = memory.search("unrelated")
    assert result[0]["retrieval_mode"] == "persistent_hybrid"
    assert result[0]["semantic_score"] == 1.0
    assert memory.last_status["degraded"] is False


@pytest.mark.parametrize(
    "vector,dimensions",
    [
        ("not-json", 2),
        ("[NaN, 1]", 2),
        ("[Infinity, 1]", 2),
        ("[0, 0]", 2),
        ('["1", 0]', 2),
        ("[true, 0]", 2),
        ("[1, 0]", 3),
        ("[]", 0),
    ],
)
def test_corrupt_embedding_is_excluded_and_repairable(memory, monkeypatch, vector, dimensions):
    write(memory, "item", "emerald")
    memory.index_pending()
    with closing(memory.store.connect()) as db, db:
        db.execute("update memory_embeddings set vector_json=?, dimensions=?", (vector, dimensions))
    with monkeypatch.context() as patch:
        defer_index(memory, patch)
        assert memory.search("unrelated") == []
        assert memory.search("emerald")[0]["retrieval_mode"] == "lexical_fallback"
    assert memory.index_pending()["indexed"] == 1
    assert memory.search("unrelated")[0]["semantic_score"] == 1.0


def test_dimension_mismatch_never_contributes_semantic_score(memory, monkeypatch):
    write(memory, "item", "emerald")
    memory.index_pending()
    monkeypatch.setattr(memory, "_embed", lambda text: [1.0, 0.0, 0.0])
    assert memory.search("unrelated") == []
    result = memory.search("emerald")[0]
    assert result["semantic_score"] == 0.0
    assert result["retrieval_mode"] == "lexical_fallback"
    assert memory.last_status["degraded"] is True


def test_invalid_query_vector_falls_back_to_lexical(memory, monkeypatch):
    write(memory, "item", "emerald")
    memory.index_pending()
    monkeypatch.setattr(memory, "_embed", lambda text: [float("nan"), 1.0])
    assert memory.search("emerald")[0]["retrieval_mode"] == "lexical_fallback"
    assert memory.last_status["degraded"] is True
    assert memory.search("unrelated") == []


def test_lexical_score_is_not_transferred_across_content_changes(memory, monkeypatch):
    write(memory, "item", "obsolete cobalt")
    memory.index_pending()
    lexical = memory.store.search("cobalt")
    write(memory, "item", "current emerald")
    defer_index(memory, monkeypatch)
    monkeypatch.setattr(memory.store, "search", lambda *args, **kwargs: lexical)
    assert memory.search("cobalt") == []


def test_large_finite_values_do_not_overflow_cosine(memory):
    assert memory._cosine([1e300, 1e300], [1e300, 1e300]) == pytest.approx(1.0)


def test_valid_row_survives_corrupt_neighbor(memory, monkeypatch):
    write(memory, "valid", "emerald")
    write(memory, "corrupt", "cobalt")
    memory.index_pending()
    with closing(memory.store.connect()) as db, db:
        db.execute("update memory_embeddings set vector_json=? where memory_key=?", (json.dumps([0, 0]), "corrupt"))
    defer_index(memory, monkeypatch)
    results = memory.search("unrelated")
    assert [row["memory_key"] for row in results] == ["valid"]


def test_empty_corpus_requires_no_embedding_inference(memory, monkeypatch):
    monkeypatch.setattr(memory, "_embed", lambda _: pytest.fail("empty corpus must not invoke inference"))
    assert memory.search("unrelated") == []
    assert memory.last_status["query_inference_attempted"] is False
    assert memory.last_status["indexed"] == 0


def test_foreground_index_repair_is_bounded_and_converges(memory, monkeypatch):
    for i in range(4):
        write(memory, f"item-{i}", f"fixture evidence {i}")
    calls = []

    def embed(text):
        calls.append(text)
        return [1.0, 0.0]

    monkeypatch.setattr(memory, "_embed", embed)
    for pending in (3, 2, 1, 0):
        calls.clear()
        memory.search("fixture")
        assert len(calls) == 2
        assert memory.last_status["indexed"] == 1
        assert memory.last_status["pending"] == pending
        assert memory.last_status["degraded"] is (pending > 0)
    calls.clear()
    memory.search("fixture")
    assert calls == ["fixture"]
    assert memory.last_status["compatible_vectors"] == 4


def test_failed_repair_does_not_discard_valid_semantic_index(memory, monkeypatch):
    write(memory, "valid", "emerald")
    memory.index_pending()
    write(memory, "pending", "cobalt")

    def embed(text):
        if text != "unrelated":
            raise PermissionError("fixture pressure")
        return [1.0, 0.0]

    monkeypatch.setattr(memory, "_embed", embed)
    results = memory.search("unrelated")
    assert [row["memory_key"] for row in results] == ["valid"]
    assert memory.last_status["degraded"] is True
    assert memory.last_status["reason"] == "PermissionError"


def test_unavailable_current_vectors_skip_query_inference(memory, monkeypatch):
    write(memory, "item", "emerald")
    defer_index(memory, monkeypatch)
    monkeypatch.setattr(memory, "_embed", lambda _: pytest.fail("no usable vectors"))
    assert memory.search("emerald")[0]["semantic_score"] == 0.0
    assert memory.last_status["query_inference_attempted"] is False


def test_persistent_repair_failure_cannot_starve_other_records(memory, monkeypatch):
    write(memory, "a-blocked", "permanent failure")
    write(memory, "b-good", "healthy fixture")
    calls = []

    def embed(text):
        calls.append(text)
        if "a-blocked" in text:
            raise PermissionError("fixture failure")
        return [1.0, 0.0]

    monkeypatch.setattr(memory, "_embed", embed)
    first = memory.index_pending(limit=1)
    assert first["failed"] == 1 and first["indexed"] == 0
    # A new object must retain progress without relying on process memory.
    restarted = HybridMemory(memory.store, memory.settings)
    monkeypatch.setattr(restarted, "_embed", embed)
    second = restarted.index_pending(limit=1)
    assert second["indexed"] == 1 and second["pending"] == 1
    assert "b-good" in calls[1]
    third = restarted.index_pending(limit=1)
    assert third["failed"] == 1 and third["pending"] == 1
    assert restarted.search("healthy")[0]["memory_key"] == "b-good"


def test_repair_rechecks_sql_content_before_committing_vector(memory, monkeypatch):
    write(memory, "item", "obsolete cobalt")

    def embed(text):
        assert "obsolete cobalt" in text
        write(memory, "item", "current emerald")
        return [1.0, 0.0]

    monkeypatch.setattr(memory, "_embed", embed)
    result = memory.index_pending(limit=1)
    assert result["indexed"] == 0 and result["changed_during_repair"] == 1
    assert result["pending"] == 1
    assert memory._stored_vectors() == {}
    monkeypatch.setattr(memory, "_embed", lambda _: [1.0, 0.0])
    assert memory.index_pending(limit=1)["indexed"] == 1
    assert memory.search("emerald")[0]["value"]["record"]["summary"] == "current emerald"


@pytest.mark.parametrize("value", [[], [True], ["1"], [0, 0], [float("nan")], [float("inf")], (1, 2)])
def test_shared_memory_vector_validation_rejects_invalid_values(value):
    from app.agent_notebooks import AgentNotebookStore

    for validate in (HybridMemory._validate_vector, AgentNotebookStore._embedding_dimensions):
        with pytest.raises(ValueError):
            validate(value)


def test_shared_memory_vector_operations():
    from app.agent_notebooks import AgentNotebookStore
    from app.memory import embedding_cosine, validate_embedding_vector

    assert HybridMemory._validate_vector is AgentNotebookStore._embedding_dimensions is validate_embedding_vector
    assert HybridMemory._cosine is embedding_cosine
    assert validate_embedding_vector([3, 4]) == [3.0, 4.0]
    assert embedding_cosine([1.0, 0.0], [-1.0, 0.0]) == -1.0
    assert embedding_cosine([1.0], [1.0, 0.0]) == 0.0
    assert embedding_cosine([0.0], [1.0]) == 0.0
    assert embedding_cosine([1e300, 1e300], [1e300, 1e300]) == pytest.approx(1.0)


def test_orphan_vectors_are_not_decoded_or_counted(memory, monkeypatch):
    write(memory, "current", "emerald")
    memory.index_pending()
    with closing(memory.store.connect()) as db, db:
        db.executemany("insert into memory_embeddings values(?,?,?,?,?,?,?)", [
            ("semantic", f"orphan-{i}", "fixture", "old", "[0,1]", 2, "old")
            for i in range(2500)
        ])
        db.execute("insert into memory_embeddings values(?,?,?,?,?,?,?)",
                   ("semantic", "current", "other-model", "old", "[0,1]", 2, "old"))
    original = memory._validate_vector
    decoded = []
    def validate(value):
        decoded.append(value)
        return original(value)
    monkeypatch.setattr(memory, "_validate_vector", validate)
    results = memory.search("unrelated")
    assert [row["memory_key"] for row in results] == ["current"]
    assert memory.last_status["indexed_vectors"] == 1
    assert memory.last_status["compatible_vectors"] == 1
    # Both SQL reads remain, but unchanged raw rows need one validation.
    assert decoded == [[1.0, 0.0]] * 2


@pytest.mark.parametrize("change,expected", [
    ("vector_json='[0,1]'", 0.0),
    ("vector_json='[NaN,1]'", 0.0),
    ("dimensions=3", 0.0),
    ("content_hash='stale'", 0.0),
])
def test_reuse_revalidates_changed_vector_rows(memory, monkeypatch, change, expected):
    write(memory, "item", "emerald")
    memory.index_pending()
    index = memory.index_pending

    def interleaved(**kwargs):
        result = index(**kwargs)
        with closing(memory.store.connect()) as db, db:
            db.execute(f"update memory_embeddings set {change}")
        return result

    monkeypatch.setattr(memory, "index_pending", interleaved)
    assert memory.search("emerald")[0]["semantic_score"] == expected
    assert memory.search("unrelated") == []


def test_reuse_does_not_restore_deleted_vector_or_stale_content(memory, monkeypatch):
    write(memory, "item", "emerald")
    memory.index_pending()
    index = memory.index_pending

    def interleaved(**kwargs):
        result = index(**kwargs)
        write(memory, "item", "current cobalt")
        with closing(memory.store.connect()) as db, db:
            db.execute("delete from memory_embeddings")
        return result

    monkeypatch.setattr(memory, "index_pending", interleaved)
    assert memory.search("emerald") == []
    assert memory.last_status["indexed_vectors"] == 0
    assert memory.last_status["query_inference_attempted"] is False


def test_reuse_is_request_local_and_optional(memory, monkeypatch):
    import app.hybrid_memory as hybrid_module

    write(memory, "item", "emerald")
    memory.index_pending()
    original = memory._validate_vector
    calls = []

    def validate(value):
        calls.append(value)
        return original(value)

    monkeypatch.setattr(memory, "_validate_vector", validate)
    expected = memory.search("emerald")
    assert len(calls) == 2
    calls.clear()
    assert memory.search("emerald") == expected
    assert len(calls) == 2
    calls.clear()
    monkeypatch.setattr(hybrid_module, "_VECTOR_REUSE_BYTES", 0)
    assert memory.search("emerald") == expected
    assert len(calls) == 3


def test_reuse_does_not_cross_model_identity(memory, monkeypatch):
    write(memory, "item", "emerald")
    memory.index_pending()
    index = memory.index_pending

    def interleaved(**kwargs):
        result = index(**kwargs)
        memory.embedding_model = "different"
        with closing(memory.store.connect()) as db, db:
            db.execute("insert into memory_embeddings select memory_kind,memory_key,"
                       "'different',content_hash,'[0,1]',2,updated_at from memory_embeddings "
                       "where model='fixture'")
        return result

    monkeypatch.setattr(memory, "index_pending", interleaved)
    assert memory.search("emerald")[0]["semantic_score"] == 0.0


def test_vector_lookup_across_batches_preserves_exact_identity(memory):
    with closing(memory.store.connect()) as db, db:
        db.executemany("insert into memory_embeddings values(?,?,?,?,?,?,?)", [
            ("semantic", f"item-{i}", "fixture", f"digest-{i}", "[1,0]", 2, "now")
            for i in range(801)
        ])
        db.execute("insert into memory_embeddings values(?,?,?,?,?,?,?)",
                   ("project", "item-0", "fixture", "wrong-kind", "[0,1]", 2, "now"))
    candidates = [{"memory_kind": "semantic", "memory_key": f"item-{i}"} for i in range(801)]
    stored = memory._stored_vectors(candidates + [candidates[0]])
    assert len(stored) == 801
    assert stored[("semantic", "item-0")] == ("digest-0", [1.0, 0.0])
    assert stored[("semantic", "item-800")] == ("digest-800", [1.0, 0.0])
    assert ("project", "item-0") not in stored
    assert memory._stored_vectors([]) == {}


def test_missing_vectors_without_lexical_match_require_no_search_hash(memory, monkeypatch):
    write(memory, "item", "emerald")
    defer_index(memory, monkeypatch)
    monkeypatch.setattr(memory, "_embed", lambda _: pytest.fail("no usable vectors"))
    monkeypatch.setattr(memory, "_hash", lambda _: pytest.fail("no evidence requires hashing"))
    assert memory.search("unrelated") == []
    assert memory.last_status["unavailable_vectors"] == 1
    assert memory.last_status["query_inference_attempted"] is False


def test_missing_vectors_still_verify_current_lexical_content(memory, monkeypatch):
    write(memory, "item", "emerald")
    defer_index(memory, monkeypatch)
    original = memory._hash
    calls = []

    def observed(text):
        calls.append(text)
        return original(text)

    monkeypatch.setattr(memory, "_hash", observed)
    result = memory.search("emerald")
    assert len(result) == 1
    assert result[0]["retrieval_mode"] == "lexical_fallback"
    assert len(calls) == 2 and calls[0] == calls[1]


def test_explicit_orphan_prune_preserves_live_rows_across_models(memory):
    for key in ("keep", "remove", "remove2"):
        write(memory, key, key)
    assert memory.index_pending()["indexed"] == 3
    with closing(memory.store.connect()) as db, db:
        db.execute("INSERT INTO memory_embeddings SELECT memory_kind,memory_key,'old-model',content_hash,vector_json,dimensions,updated_at FROM memory_embeddings")
        db.execute("DELETE FROM durable_memory WHERE memory_key LIKE 'remove%'")
    with patch_no_embedding(memory):
        cursor, removed, examined = 0, 0, 0
        while cursor is not None:
            batch = memory.prune_orphaned_embeddings(limit=2, after_rowid=cursor)
            assert batch["examined"] <= 2
            removed += batch["removed"]
            examined += batch["examined"]
            cursor = batch["next_after_rowid"]
        assert (removed, examined) == (4, 6)
        assert memory.prune_orphaned_embeddings()["removed"] == 0
    with closing(memory.store.connect()) as db:
        assert [tuple(row) for row in db.execute("SELECT memory_key,model FROM memory_embeddings ORDER BY model")] == [
            ("keep", "fixture"), ("keep", "old-model")
        ]
    assert memory.store.get("semantic", "keep") is not None


def patch_no_embedding(memory):
    from unittest.mock import patch

    return patch.object(memory, "_embed", side_effect=AssertionError("maintenance must not infer"))


@pytest.mark.parametrize("limit", [True, 0, -1, 257, 1.5])
def test_orphan_prune_rejects_unbounded_or_invalid_limits(memory, limit):
    with pytest.raises(ValueError):
        memory.prune_orphaned_embeddings(limit=limit)
