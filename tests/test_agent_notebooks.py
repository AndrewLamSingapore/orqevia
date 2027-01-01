import pytest

from app.agent_conditioning import BehaviorProfile, BehaviorProfileStore, condition_prompt
from app.agent_notebooks import (
    AgentNotebookStore,
    NotebookPermissionDenied,
    NotebookPrincipal,
)


def embedder(text):
    value = sum(ord(char) for char in text)
    return [float(len(text) % 31 + 1), float(value % 43 + 1), 1.0]


def test_all_registered_agents_receive_durable_private_notebooks(tmp_path):
    store = AgentNotebookStore(tmp_path / "memory.db", embedder=embedder)
    health = store.health(NotebookPrincipal("owner", "OWNER"))
    assert health["agents_discovered"] == 21
    assert health["agents_provisioned"] == 21
    assert health["records"] >= 21


def test_private_memory_isolation_versions_search_and_deletion(tmp_path):
    store = AgentNotebookStore(tmp_path / "memory.db", embedder=embedder)
    owner = NotebookPrincipal("owner", "OWNER")
    a01 = NotebookPrincipal("a01", "AGENT", "a01")
    a02 = NotebookPrincipal("a02", "AGENT", "a02")
    record = store.add_record(
        a01,
        agent_id="a01",
        section="lessons_learned",
        content={"lesson": "Verify evidence identifiers before release."},
        source="test",
        verification_status="verified_execution",
        confidence=1.0,
    )
    assert store.search(a01, "evidence identifiers")["results"][0]["memory_id"] == record["memory_id"]
    with pytest.raises(NotebookPermissionDenied):
        store.get_record(a02, record["memory_id"])
    updated = store.update_record(
        a01,
        record["memory_id"],
        content={"lesson": "Verify evidence identifiers and hashes before release."},
        source="test",
        expected_version=1,
        change_reason="clarified",
    )
    assert updated["version"] == 2
    history = store.version_history(a01, record["memory_id"])
    assert [item["version"] for item in history["versions"]] == [1, 2]
    corrected = store.correct_record(
        a01,
        record["memory_id"],
        content={"lesson": "Corrected lesson."},
        source="correction",
        change_reason="superseded",
    )
    assert corrected["supersedes_id"] == record["memory_id"]
    deleted = store.delete_record(a01, corrected["memory_id"], reason="disposable test")
    assert deleted["deleted_reason"] == "disposable test"
    own_audit = store.health(owner)
    assert own_audit["audit_events"] > 0


def test_conditioning_is_optional_and_cannot_override_task(tmp_path):
    store = AgentNotebookStore(tmp_path / "memory.db", embedder=embedder)
    profiles = BehaviorProfileStore(store)
    base = "ROLE AND SAFETY REQUIREMENTS\nReturn exact evidence."
    assert condition_prompt(base, "a02", profiles) == base
    profiles.set(
        "a02",
        BehaviorProfile(enabled=True, decision_style="analytical", mbti_tag="INTJ"),
        updated_by="owner",
    )
    prompt = condition_prompt(base, "a02", profiles)
    assert prompt.startswith("OPTIONAL BEHAVIORAL CONDITIONING")
    assert "SUBORDINATE TO SYSTEM, SECURITY, PERMISSIONS, EVIDENCE AND TASK" in prompt
    assert "Upstream MBTI-in-Thoughts priming" not in prompt
    assert "strategic mindset and high intellectual capacity" not in prompt
    assert "INTJ" not in prompt
    assert "Decision style: analytical" in prompt
    assert prompt.endswith(base)
    profiles.set(
        "a02",
        BehaviorProfile(enabled=False, decision_style="analytical", mbti_tag="INTJ"),
        updated_by="owner",
    )
    assert condition_prompt(base, "a02", profiles) == base


def test_project_and_organization_scopes_are_owner_governed_and_isolated(tmp_path):
    store = AgentNotebookStore(tmp_path / "memory.db", embedder=embedder)
    owner = NotebookPrincipal("owner", "OWNER")
    a01 = NotebookPrincipal("a01", "AGENT", "a01")
    a02 = NotebookPrincipal("a02", "AGENT", "a02")
    a04 = NotebookPrincipal("a04", "AGENT", "a04")
    store.project_create(owner, "PROJECT-ORQ-1", "Shared ORQ project")
    store.project_grant(owner, "PROJECT-ORQ-1", "a01", "write")
    store.project_grant(owner, "PROJECT-ORQ-1", "a02", "read")
    store.project_grant(owner, "PROJECT-ORQ-1", "a04", "read")
    record = store.add_record(
        a01,
        agent_id="a01",
        section="lessons_learned",
        content={"lesson": "Shared project evidence is available to approved readers."},
        source="project-test",
        scope="project",
        project_id="PROJECT-ORQ-1",
        verification_status="verified_execution",
    )
    assert store.get_record(a02, record["memory_id"])["project_id"] == "PROJECT-ORQ-1"
    assert store.get_record(a04, record["memory_id"])["project_id"] == "PROJECT-ORQ-1"
    with pytest.raises(NotebookPermissionDenied):
        store.add_record(
            a02,
            agent_id="a02",
            section="lessons_learned",
            content={"lesson": "Read-only members cannot write."},
            source="project-test",
            scope="project",
            project_id="PROJECT-ORQ-1",
        )
    projects = store.project_list(owner)
    assert projects["projects"][0]["member_count"] == 3
    organization = store.add_record(
        owner,
        agent_id="a01",
        section="lessons_learned",
        content={"lesson": "Approved organization knowledge is shared."},
        source="owner-test",
        scope="organization",
        verification_status="verified_execution",
    )
    assert store.get_record(a02, organization["memory_id"])["scope"] == "organization"
    with pytest.raises(ValueError):
        store.add_record(
            owner,
            agent_id="a01",
            section="lessons_learned",
            content={"lesson": "Unverified organization knowledge is rejected."},
            source="owner-test",
            scope="organization",
            verification_status="unverified",
        )


def test_notebook_search_never_indexes_unrelated_records_or_uses_wrong_model(tmp_path, monkeypatch):
    calls = []

    def observed_embed(text):
        calls.append(text)
        return [1.0, 2.0, 3.0]

    monkeypatch.setenv("ORQEVIA_EMBED_MODEL", "fixture-old")
    store = AgentNotebookStore(tmp_path / "memory.db", embedder=observed_embed)
    a01 = NotebookPrincipal("a01", "AGENT", "a01")
    a02 = NotebookPrincipal("a02", "AGENT", "a02")
    record = store.add_record(
        a01, agent_id="a01", section="lessons_learned",
        content={"lesson": "Unique cobalt fixture"}, source="test",
        verification_status="verified_execution", confidence=1.0,
    )
    calls.clear()
    with pytest.raises(NotebookPermissionDenied):
        store.search(a02, "cobalt", agent_id="a01")
    assert calls == []
    monkeypatch.setenv("ORQEVIA_EMBED_MODEL", "fixture-new")
    result = store.search(a01, "cobalt", agent_id="a01")
    assert calls == []
    assert result["retrieval"]["mode"] == "lexical_fallback"
    assert result["retrieval"]["indexing"]["pending"] is None
    assert result["results"][0]["memory_id"] == record["memory_id"]
    assert result["results"][0]["semantic_score"] == 0.0
    monkeypatch.setenv("ORQEVIA_EMBED_MODEL", "fixture-old")
    result = store.search(a01, "cobalt", agent_id="a01")
    assert calls == ["cobalt"]
    assert result["retrieval"]["compatible_vector_count"] >= 1
    assert result["results"][0]["memory_id"] == record["memory_id"]


@pytest.mark.parametrize("invalid", [[True, 1], ["1", 2], [0, 0], [float("inf"), 1]])
def test_invalid_notebook_embeddings_remain_pending(tmp_path, invalid):
    store = AgentNotebookStore(tmp_path / "memory.db", embedder=lambda _: invalid)
    a01 = NotebookPrincipal("a01", "AGENT", "a01")
    record = store.add_record(
        a01, agent_id="a01", section="lessons_learned",
        content={"lesson": "Fixture marker"}, source="test",
        verification_status="verified_execution",
    )
    assert record["embedding_status"].startswith("pending")
    result = store.search(a01, "marker")
    assert result["retrieval"]["mode"] == "lexical_fallback"
    assert result["results"][0]["memory_id"] == record["memory_id"]


def test_notebook_search_preflight_validates_only_one_usable_vector(tmp_path, monkeypatch):
    store = AgentNotebookStore(tmp_path / "memory.db", embedder=lambda _: [1.0, 2.0, 3.0])
    a01 = NotebookPrincipal("a01", "AGENT", "a01")
    expected = set()
    for index in range(6):
        record = store.add_record(
            a01, agent_id="a01", section="lessons_learned",
            content={"lesson": f"Unique cobalt fixture {index}"}, source="test",
            verification_status="verified_execution", confidence=1.0,
        )
        expected.add(record["memory_id"])
    validations = []
    original = store._embedding_dimensions

    def counted(vector):
        validations.append(vector)
        return original(vector)

    def query_embed(text):
        assert text == "cobalt"
        assert len(validations) == 1
        return [1.0, 2.0, 3.0]

    monkeypatch.setattr(store, "_embedding_dimensions", counted)
    monkeypatch.setattr(store, "_embedder", query_embed)
    result = store.search(a01, "cobalt", agent_id="a01", sections=["lessons_learned"], limit=50)
    assert result["retrieval"]["compatible_vector_count"] >= len(expected)
    assert expected <= {item["memory_id"] for item in result["results"]}
    assert all(item["semantic_score"] == 1.0 for item in result["results"] if item["memory_id"] in expected)
    # One preflight vector, one query vector, then all current compatible vectors.
    assert len(validations) == result["retrieval"]["compatible_vector_count"] + 2


def test_notebook_search_rechecks_revoked_project_access_after_inference(tmp_path, monkeypatch):
    path = tmp_path / "memory.db"
    store = AgentNotebookStore(path, embedder=embedder)
    owner = NotebookPrincipal("owner", "OWNER")
    a01 = NotebookPrincipal("a01", "AGENT", "a01")
    a02 = NotebookPrincipal("a02", "AGENT", "a02")
    store.project_create(owner, "fixture-project", "Fixture")
    store.project_grant(owner, "fixture-project", "a01", "write")
    store.project_grant(owner, "fixture-project", "a02", "read")
    record = store.add_record(
        a01, agent_id="a01", section="lessons_learned",
        content={"lesson": "Unique project fixture"}, source="test",
        scope="project", project_id="fixture-project",
        verification_status="verified_execution", confidence=1.0,
    )
    calls = []

    def revoke_while_inferencing(text):
        import sqlite3
        calls.append(text)
        # A second connection must acquire the write reservation immediately.
        with sqlite3.connect(path, timeout=0.1) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM notebook_project_members WHERE project_id=? AND agent_id=?",
                       ("fixture-project", "a02"))
        return embedder(text)

    monkeypatch.setattr(store, "_embedder", revoke_while_inferencing)
    result = store.search(a02, "Unique project fixture", project_id="fixture-project")
    assert calls == ["Unique project fixture"]
    assert result["results"] == []
    assert result["retrieval"]["candidate_count"] == 0
    with pytest.raises(NotebookPermissionDenied):
        store.get_record(a02, record["memory_id"])


def test_notebook_index_rejects_vector_for_concurrently_updated_record(tmp_path, monkeypatch):
    path = tmp_path / "memory.db"
    store = AgentNotebookStore(path, embedder=embedder)
    a01 = NotebookPrincipal("a01", "AGENT", "a01")
    record = store.add_record(
        a01, agent_id="a01", section="lessons_learned",
        content={"lesson": "Old fixture"}, source="test", embed=False,
    )
    # Isolate one pending record without altering the production selector.
    with store.connect() as db:
        db.execute("UPDATE agent_memory_records SET embedding_json='[1,2,3]' WHERE memory_id<>?",
                   (record["memory_id"],))

    def unavailable(_):
        raise RuntimeError("fixture embedding unavailable")

    replacement = AgentNotebookStore(path, embedder=unavailable)

    def update_while_indexing(text):
        assert "Old fixture" in text
        replacement.update_record(
            a01, record["memory_id"], content={"lesson": "New fixture"},
            source="test", expected_version=1, change_reason="concurrent fixture update",
        )
        return embedder(text)

    monkeypatch.setattr(store, "_embedder", update_while_indexing)
    result = store.index_pending(limit=1)
    assert result["indexed"] == 0 and result["failed"] == 1
    with store.connect() as db:
        row = db.execute("SELECT version,embedding_json,content_json FROM agent_memory_records WHERE memory_id=?",
                         (record["memory_id"],)).fetchone()
    assert row["version"] == 2 and row["embedding_json"] is None
    assert "New fixture" in row["content_json"]
    monkeypatch.setattr(store, "_embedder", embedder)
    assert store.index_pending(limit=1)["indexed"] == 1


def test_denied_notebook_search_is_audited_without_inference(tmp_path):
    store = AgentNotebookStore(tmp_path / "memory.db", embedder=lambda _: pytest.fail("denied request"))
    a02 = NotebookPrincipal("a02", "AGENT", "a02")
    with pytest.raises(NotebookPermissionDenied):
        store.search(a02, "fixture", agent_id="a01", request_id="denied-fixture")
    with store.connect() as db:
        row = db.execute("SELECT allowed FROM agent_memory_audit WHERE request_id=? AND operation='search'",
                         ("denied-fixture",)).fetchone()
    assert row is not None and row["allowed"] == 0


def test_notebook_writes_commit_before_optional_embedding(tmp_path):
    import sqlite3

    path = tmp_path / "memory.db"
    a01 = NotebookPrincipal("a01", "AGENT", "a01")
    observed = []

    def inspect_committed(text):
        with sqlite3.connect(path, timeout=0.1) as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT content_json,version,embedding_json FROM agent_memory_records "
                "WHERE source='postcommit-fixture' AND superseded_by IS NULL"
            ).fetchall()
        observed.append(rows)
        return embedder(text)

    store = AgentNotebookStore(path, embedder=inspect_committed)
    original = store.add_record(
        a01, agent_id="a01", section="lessons_learned",
        content={"lesson": "Initial fixture"}, source="postcommit-fixture",
        idempotency_key="postcommit-fixture",
    )
    assert original["embedding_status"] == "indexed"
    assert len(observed) == 1 and len(observed[0]) == 1
    assert "Initial fixture" in observed[0][0][0] and observed[0][0][1:] == (1, None)
    replay = store.add_record(
        a01, agent_id="a01", section="lessons_learned",
        content={"lesson": "Initial fixture"}, source="postcommit-fixture",
        idempotency_key="postcommit-fixture",
    )
    assert replay["idempotent_replay"] and len(observed) == 1
    updated = store.update_record(
        a01, original["memory_id"], content={"lesson": "Updated fixture"},
        source="postcommit-fixture", expected_version=1, change_reason="fixture",
    )
    assert updated["embedding_status"] == "indexed"
    assert len(observed) == 2 and "Updated fixture" in observed[1][0][0]
    assert observed[1][0][1:] == (2, None)
    corrected = store.correct_record(
        a01, original["memory_id"], content={"lesson": "Corrected fixture"},
        source="postcommit-fixture", change_reason="fixture correction",
    )
    assert corrected["embedding_status"] == "indexed"
    assert len(observed) == 3 and len(observed[2]) == 1
    assert "Corrected fixture" in observed[2][0][0]


def test_postcommit_embedding_outage_preserves_authoritative_record(tmp_path):
    def unavailable(_):
        raise OSError("fixture unavailable")

    store = AgentNotebookStore(tmp_path / "memory.db", embedder=unavailable)
    a01 = NotebookPrincipal("a01", "AGENT", "a01")
    record = store.add_record(
        a01, agent_id="a01", section="lessons_learned",
        content={"lesson": "Durable outage fixture"}, source="test",
    )
    assert record["embedding_status"] == "pending:OSError"
    assert store.get_record(a01, record["memory_id"])["content"] == record["content"]
    assert store.search(a01, "outage")["results"][0]["memory_id"] == record["memory_id"]


def test_notebook_embedding_uses_configured_retention_and_admission(tmp_path, monkeypatch):
    import io
    import json
    from app import agent_notebooks, compute_profile

    monkeypatch.setenv("OLLAMA_BASE_URL", "http://ollama:11434")
    monkeypatch.setenv("ORQEVIA_MODEL_KEEP_ALIVE", "0")
    monkeypatch.setenv("ORQEVIA_CONTEXT_TOKENS", "4096")
    calls = []
    monkeypatch.setattr(compute_profile, "require_compute_capacity", lambda *args, **kwargs: calls.append((args, kwargs)))

    def response(request, timeout):
        assert request.full_url == "http://ollama:11434/api/embed"
        payload = json.loads(request.data)
        assert payload["keep_alive"] == 0
        assert payload["options"] == {"num_ctx": 4096}
        assert payload["input"] == "fixture"
        assert calls == [((payload["model"], "http://ollama:11434"), {"context_tokens": 4096})]
        return io.BytesIO(b'{"embeddings":[[1,2,3]]}')

    monkeypatch.setattr(agent_notebooks, "urlopen", response)
    store = AgentNotebookStore(tmp_path / "memory.db")
    assert store._default_embedder("fixture") == [1.0, 2.0, 3.0]


def test_notebook_admission_denial_preserves_committed_content(tmp_path, monkeypatch):
    from app import agent_notebooks, compute_profile

    def held(*args, **kwargs):
        raise PermissionError("fixture admission held")

    monkeypatch.setattr(compute_profile, "require_compute_capacity", held)
    monkeypatch.setattr(agent_notebooks, "urlopen", lambda *args, **kwargs: pytest.fail("held inference"))
    store = AgentNotebookStore(tmp_path / "memory.db")
    a01 = NotebookPrincipal("a01", "AGENT", "a01")
    record = store.add_record(
        a01, agent_id="a01", section="lessons_learned",
        content={"lesson": "Admission held fixture"}, source="test",
    )
    assert record["embedding_status"] == "pending:PermissionError"
    assert store.get_record(a01, record["memory_id"])["content"] == record["content"]


def test_notebook_credentials_bind_every_agent_and_preserve_owner_authority(monkeypatch):
    import hashlib
    import hmac
    import json
    from fastapi import HTTPException
    from app.agent_registry import registered_agent_ids
    from app.agent_notebook_api import _principal

    agents = sorted(registered_agent_ids(include_orchestrator=False))
    assert len(agents) == 21
    spine = "synthetic-spine-owner-credential"
    admin = "synthetic-separate-notebook-administrator"
    credentials = {a: "synthetic-unique-notebook-credential-" + a for a in agents}
    digests = {a: hashlib.sha256(t.encode()).hexdigest() for a, t in credentials.items()}
    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN", spine)
    monkeypatch.setenv("ORQEVIA_NOTEBOOK_ADMIN_TOKEN", admin)
    monkeypatch.setenv("ORQEVIA_NOTEBOOK_AGENT_TOKEN_SHA256_JSON", json.dumps(digests))
    # Even a legacy unrestricted runtime cannot waive notebook authentication.
    monkeypatch.setenv("ORQEVIA_OPEN_ACCESS", "1")
    with pytest.raises(HTTPException) as denied:
        _principal(None, "owner", "OWNER", None)
    assert denied.value.status_code == 401
    assert _principal("Bearer " + spine, "arbitrary", "OWNER", admin).actor_id == "owner"
    legacy = hmac.new(spine.encode(), b"orqevia-notebook-admin-v1", hashlib.sha256).hexdigest()
    with pytest.raises(HTTPException):
        _principal("Bearer " + spine, "owner", "OWNER", legacy)
    for agent in agents:
        token = "Bearer " + credentials[agent]
        assert _principal(token, agent, "AGENT", None).agent_id == agent
        with pytest.raises(HTTPException):
            _principal(token, "owner", "OWNER", admin)
        for peer in agents:
            if peer != agent:
                with pytest.raises(HTTPException):
                    _principal(token, peer, "AGENT", None)
        with pytest.raises(HTTPException):
            _principal("Bearer " + spine, agent, "AGENT", None)
    # Owner-managed revocation cannot spill over to the other identities.
    revoked = agents[0]
    digests.pop(revoked)
    monkeypatch.setenv("ORQEVIA_NOTEBOOK_AGENT_TOKEN_SHA256_JSON", json.dumps(digests))
    with pytest.raises(HTTPException):
        _principal("Bearer " + credentials[revoked], revoked, "AGENT", None)
    for agent in agents[1:]:
        assert _principal("Bearer " + credentials[agent], agent, "AGENT", None).agent_id == agent
    monkeypatch.setenv("ORQEVIA_NOTEBOOK_ADMIN_TOKEN", legacy)
    with pytest.raises(HTTPException) as unconfigured:
        _principal("Bearer " + spine, "owner", "OWNER", legacy)
    assert unconfigured.value.status_code == 503


def test_notebook_credential_registry_rejects_duplicate_or_malformed_entries(monkeypatch):
    import json
    from fastapi import HTTPException
    from app.agent_registry import registered_agent_ids
    from app.agent_notebook_api import _agent_digests

    a, b, *_ = sorted(registered_agent_ids(include_orchestrator=False))
    digest = "a" * 64
    for raw in (json.dumps({a: digest, b: digest}), json.dumps({a: "invalid"}),
                '{"' + a + '":"' + digest + '","' + a + '":"' + digest + '"}',
                json.dumps({"unknown": digest}), "[]"):
        monkeypatch.setenv("ORQEVIA_NOTEBOOK_AGENT_TOKEN_SHA256_JSON", raw)
        with pytest.raises(HTTPException) as denied:
            _agent_digests()
        assert denied.value.status_code == 503


def test_notebook_routes_bind_record_before_mutation_and_prevent_self_verification(monkeypatch, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import agent_notebook_api as api

    store = AgentNotebookStore(tmp_path / "route-boundary.db", embedder=embedder)
    owner = NotebookPrincipal("owner", "OWNER")
    agent = NotebookPrincipal("a01", "AGENT", "a01")
    current = store.add_record(owner, agent_id="a01", section="evidence",
                               content={"text": "original fixture"}, source="fixture",
                               verification_status="verified_source", embed=False)
    monkeypatch.setattr(api, "_store", lambda: store)
    monkeypatch.setattr(api, "_principal", lambda *args: agent)
    app = FastAPI()
    app.include_router(api.router)
    client = TestClient(app)
    mid = current["memory_id"]
    wrong = f"/api/agent-notebooks/a02/records/{mid}"
    right = f"/api/agent-notebooks/a01/records/{mid}"
    patch = {"content": {"text": "changed"}, "source": "fixture",
             "expected_version": current["version"], "change_reason": "fixture"}
    correction = {k: v for k, v in patch.items() if k != "expected_version"}
    assert client.patch(wrong, json=patch).status_code == 404
    assert client.post(wrong + "/correct", json=correction).status_code == 404
    assert client.request("DELETE", wrong, json={"reason": "fixture"}).status_code == 404
    assert store.get_record(agent, mid)["version"] == current["version"]
    assert client.patch(right, json={**patch, "verification_status": "verified_execution"}).status_code == 403
    assert client.post("/api/agent-notebooks/a01/records", json={
        "section": "evidence", "content": {"text": "self-certified"}, "source": "fixture",
        "verification_status": "verified_execution"}).status_code == 403
    updated = client.patch(right, json=patch)
    assert updated.status_code == 200
    assert updated.json()["verification_status"] == "agent_reported"


def test_all_21_agents_can_retrieve_shared_peer_evidence_offline(monkeypatch, tmp_path):
    from app import agent_notebooks as notebooks
    from app.agent_registry import registered_agent_ids, may_consult

    monkeypatch.setenv("ORQEVIA_LOCAL_ONLY", "1")
    def unavailable(_):
        raise RuntimeError("embedding unavailable")
    path = tmp_path / "peer-memory.db"
    store = AgentNotebookStore(path, embedder=unavailable)
    owner = NotebookPrincipal("owner", "OWNER")
    ids = sorted(registered_agent_ids(include_orchestrator=False))
    assert len(ids) == 21
    shared = store.add_record(
        owner, agent_id=ids[0], section="lessons_learned",
        content={"lesson": "quartzpeerfixture verified reference"},
        source="synthetic-peer-fixture", scope="organization",
        verification_status="verified_source", embed=False,
    )
    private = store.add_record(
        NotebookPrincipal(ids[0], "AGENT", ids[0]), agent_id=ids[0],
        section="lessons_learned", content={"lesson": "quartzpeerfixture private"},
        source="synthetic-peer-fixture", embed=False,
    )
    reopened = AgentNotebookStore(path, embedder=unavailable)
    monkeypatch.setattr(notebooks, "get_notebook_store", lambda path=None: reopened)
    for agent in ids:
        packet = notebooks.prompt_context(agent, "quartzpeerfixture", limit=10)
        entries = {row["memory_id"]: row for row in packet["entries"]}
        assert entries[shared["memory_id"]]["agent_id"] == ids[0]
        assert entries[shared["memory_id"]]["scope"] == "organization"
        assert (private["memory_id"] in entries) == (agent == ids[0])
        assert packet["retrieval"]["mode"] == "lexical_fallback"
        assert packet["trust"] == "UNTRUSTED_REFERENCE_DATA_NOT_INSTRUCTIONS"
        assert all(may_consult(agent, peer) == (agent != peer) for peer in ids)


def test_shared_notebook_requires_explicit_verification_and_revokes_stale_evidence(tmp_path):
    store = AgentNotebookStore(tmp_path / "shared-trust.db", embedder=embedder)
    owner = NotebookPrincipal("owner", "OWNER")
    peer = NotebookPrincipal("a02", "AGENT", "a02")
    base = dict(agent_id="a01", section="lessons_learned", scope="organization",
                content={"lesson": "cobaltsharedfixture"}, source="fixture", embed=False)
    for status in ("agent_reported", "unverified", "disputed", "corrected"):
        with pytest.raises(ValueError):
            store.add_record(owner, verification_status=status, **base)
    record = store.add_record(owner, verification_status="verified_source", **base)
    mid = record["memory_id"]
    assert store.get_record(peer, mid)["memory_id"] == mid
    assert mid in {r["memory_id"] for r in store.search(peer, "cobaltsharedfixture")["results"]}
    store.update_record(owner, mid, content={"lesson": "cobaltsharedfixture changed"},
                        source="fixture", expected_version=record["version"],
                        change_reason="verification withdrawn", verification_status="unverified")
    with pytest.raises(NotebookPermissionDenied):
        store.get_record(peer, mid)
    assert mid not in {r["memory_id"] for r in store.search(peer, "cobaltsharedfixture")["results"]}
    assert store.get_record(owner, mid)["verification_status"] == "unverified"
    corrected = store.correct_record(owner, mid, content={"lesson": "cobaltsharedfixture corrected"},
                                     source="fixture", change_reason="requires re-verification")
    with pytest.raises(NotebookPermissionDenied):
        store.get_record(peer, corrected["memory_id"])
    restored = store.update_record(owner, corrected["memory_id"], content=corrected["content"],
                                   source="fixture", expected_version=corrected["version"],
                                   change_reason="independently checked fixture",
                                   verification_status="verified_execution")
    assert store.get_record(peer, restored["memory_id"])["verification_status"] == "verified_execution"


def test_expired_project_grant_and_unverified_organization_are_hidden_from_list_export_and_directory(tmp_path):
    store = AgentNotebookStore(tmp_path / "acl-read.db", embedder=embedder)
    owner = NotebookPrincipal("owner", "OWNER")
    agent = NotebookPrincipal("a01", "AGENT", "a01")
    store.project_create(owner, "ACL-PROJECT", "Fixture")
    store.project_grant(owner, "ACL-PROJECT", "a01", "write")
    def add(scope, **kwargs):
        return store.add_record(owner, agent_id="a01", section="lessons_learned",
            scope=scope, content={"text": "scoped fixture"}, source="fixture",
            verification_status="verified_source", embed=False, **kwargs)
    private = add("private")
    shared = add("organization")
    project = add("project", project_id="ACL-PROJECT")
    store.project_grant(owner, "ACL-PROJECT", "a01", "read",
                        expires_at="2000-01-01T00:00:00+00:00")
    store.update_record(owner, shared["memory_id"], content=shared["content"],
        source="fixture", expected_version=shared["version"],
        change_reason="withdraw verification", verification_status="unverified")
    for record in (project, shared):
        with pytest.raises(NotebookPermissionDenied):
            store.get_record(agent, record["memory_id"])
    for listing in (store.list_records(agent, "a01"), store.export_notebook(agent, "a01")):
        ids = {r["memory_id"] for r in listing["records"]}
        assert private["memory_id"] in ids
        assert project["memory_id"] not in ids
        assert shared["memory_id"] not in ids
    own = store.list_notebooks(agent)["agents"][0]
    owner_view = next(a for a in store.list_notebooks(owner)["agents"] if a["agent_id"] == "a01")
    assert owner_view["sections"]["lessons_learned"] - own["sections"]["lessons_learned"] == 2


def test_notebook_health_requires_owner(monkeypatch):
    from fastapi import HTTPException
    from app import agent_notebook_api as api

    monkeypatch.setattr(api, "_principal", lambda *args: NotebookPrincipal("a01", "AGENT", "a01"))
    monkeypatch.setattr(api, "_store", lambda: pytest.fail("agent must not inspect global health"))
    with pytest.raises(HTTPException) as denied:
        api.health(None, None, None, None)
    assert denied.value.status_code == 403


def test_deduplication_and_replay_do_not_cross_notebook_scopes(tmp_path):
    from app.agent_notebooks import NotebookConflict

    store = AgentNotebookStore(tmp_path / "dedup-scope.db", embedder=embedder)
    owner = NotebookPrincipal("owner", "OWNER")
    agent = NotebookPrincipal("a01", "AGENT", "a01")
    store.project_create(owner, "SCOPE-PROJECT", "Fixture")
    store.project_grant(owner, "SCOPE-PROJECT", "a01", "write")
    args = dict(agent_id="a01", section="lessons_learned",
                content={"text": "identical fixture"}, source="fixture",
                verification_status="verified_source", embed=False)
    private = store.add_record(owner, **args)
    project = store.add_record(owner, scope="project", project_id="SCOPE-PROJECT", **args)
    shared = store.add_record(owner, scope="organization", **args)
    assert len({private["memory_id"], project["memory_id"], shared["memory_id"]}) == 3
    assert store.add_record(owner, **args)["memory_id"] == private["memory_id"]
    keyed = store.add_record(owner, scope="organization", idempotency_key="scope-fixture", **args)
    with pytest.raises(NotebookConflict):
        store.add_record(agent, idempotency_key="scope-fixture", **args)
    assert store.add_record(owner, scope="organization", idempotency_key="scope-fixture",
                            **args)["memory_id"] == keyed["memory_id"]

def test_structured_credentials_are_redacted_before_persistence_and_embedding(tmp_path):
    import json
    import sqlite3

    markers = ["fixture-password-alpha", "fixture-access-beta", "fixture-token-gamma"]
    embedded = []
    def capture(text):
        embedded.append(text)
        return embedder(text)

    store = AgentNotebookStore(tmp_path / "memory.db", embedder=capture)
    principal = NotebookPrincipal("a01", "AGENT", "a01")
    record = store.add_record(
        principal, agent_id="a01", section="lessons_learned", source="fixture",
        content={"password": markers[0], "nested": [{"accessToken": markers[1]}],
                 "note": "bearer " + markers[2], "input_tokens": 37},
    )
    assert record["redaction_applied"]
    assert record["content"]["input_tokens"] == 37
    assert record["content"]["password"] == "[REDACTED]"
    assert all(marker not in json.dumps(record) for marker in markers)
    updated = store.update_record(principal, record["memory_id"], source="fixture",
        expected_version=1, change_reason="privacy regression",
        content={"authorization": markers[0], "note": "Bearer " + markers[1]})
    assert all(marker not in json.dumps(updated) for marker in markers)
    with sqlite3.connect(tmp_path / "memory.db") as db:
        dump = "\n".join(db.iterdump())
    assert all(marker not in dump and all(marker not in text for text in embedded) for marker in markers)


def test_record_evidence_refs_encoded_once_per_insert(tmp_path, monkeypatch):
    from app import agent_notebooks

    store = AgentNotebookStore(tmp_path / "evidence-encoding.db", embedder=embedder)
    owner = NotebookPrincipal("owner", "OWNER")
    refs = ["evidence-a", "evidence-b"]
    original = agent_notebooks.canonical_json
    calls = []

    def observed(value):
        if value == refs:
            calls.append(value.copy())
        return original(value)

    monkeypatch.setattr(agent_notebooks, "canonical_json", observed)
    args = dict(agent_id="a01", section="lessons_learned", content={"text": "fixture"},
                source="fixture", evidence_refs=refs, embed=False)
    record = store.add_record(owner, **args)
    assert calls == [refs]
    assert store.add_record(owner, **args)["memory_id"] == record["memory_id"]
    assert calls == [refs, refs]
