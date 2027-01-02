import hashlib
import json
from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest
from app.local_knowledge import sha

def test_local_generation_defaults_to_fast_non_slow_model():
    from app.local_knowledge import GENERATION_MODEL
    assert GENERATION_MODEL=='gemma3:4b'

def test_actual_additive_interface_registration_keeps_specific_knowledge_routes_first():
    import runpy
    from pathlib import Path
    extend=runpy.run_path(str(Path(__file__).resolve().parents[1]/'deploy/extend-abex-interface.py'))['extend_interface']
    namespace={'__package__':'app'}
    exec(extend('from fastapi import FastAPI\napp=FastAPI()\n'),namespace)
    client=TestClient(namespace['app'],base_url='https://abex.test')
    # A missing identity must reach the private boundary, rather than the
    # observation adapter's unknown-path 404. No live dependency is contacted.
    assert client.get('/api/orqevia/knowledge/health').status_code==401
    assert client.get('/api/orqevia/not-a-route').status_code==404

def test_dedicated_interface_registers_private_knowledge_before_the_observation_adapter():
    from pathlib import Path
    source=(Path(__file__).resolve().parents[1]/'app/interface_server.py').read_text(encoding='utf-8')
    knowledge=source.index('from .local_knowledge_bridge import router as knowledge_bridge_router')
    observations=source.index('from .orqevia_bridge import router as intelligence_bridge_router')
    assert knowledge < observations

def test_private_service_requires_existing_service_token_and_exact_owner(monkeypatch,tmp_path):
    from app import local_knowledge_service as service
    monkeypatch.setenv('ORQEVIA_SERVICE_TOKEN','fixture-existing-authority-token')
    monkeypatch.setenv('ORQEVIA_OWNER_ACCOUNT','owner:fixture')
    monkeypatch.setattr(service,'ROOT',tmp_path)
    class FakeEngine:
        def list_documents(self):return {'documents':[{'source':'private.txt'}]}
    monkeypatch.setattr(service,'ENGINE',FakeEngine())
    client=TestClient(service.app)
    path='/documents'
    assert client.get(path).status_code==401
    headers={'Authorization':'Bearer fixture-existing-authority-token','X-ORQEVIA-Owner':hashlib.sha256(b'owner:other').hexdigest()}
    assert client.get(path,headers=headers).status_code==403
    headers['X-ORQEVIA-Owner']=hashlib.sha256(b'owner:fixture').hexdigest()
    response=client.get(path,headers=headers)
    assert response.status_code==200 and response.json()['documents'][0]['source']=='private.txt'
    assert 'no-store' in response.headers['cache-control']

def test_private_bridge_uses_server_owner_binding_and_does_not_forward_cookies(monkeypatch):
    from app import local_knowledge_bridge as bridge
    monkeypatch.setenv('ORQEVIA_SPINE_TOKEN','fixture-existing-authority-token')
    monkeypatch.setattr(bridge.existing,'access',lambda req,mutation: 'pwa:fixture')
    monkeypatch.setattr(bridge.existing.pwa_sessions,'require_session',lambda req:{'ownerAccountId':'owner:fixture'})
    monkeypatch.delenv('ORQEVIA_LOCAL_INTELLIGENCE_URL',raising=False)
    recorded=[]
    def target(req):
        recorded.append(req)
        assert req.url.host in {'host.docker.internal','knowledge'} and req.url.port==8150
        assert req.headers['Authorization']=='Bearer fixture-existing-authority-token'
        assert req.headers['X-ORQEVIA-Owner']==hashlib.sha256(b'owner:fixture').hexdigest()
        assert 'cookie' not in req.headers
        return httpx.Response(200,json={'documents':[]})
    original=httpx.AsyncClient
    monkeypatch.setattr(bridge.httpx,'AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(target),**kwargs))
    app=FastAPI();app.include_router(bridge.router)
    client=TestClient(app,base_url='https://abex.test',cookies={bridge.existing.pwa_sessions.COOKIE:'fixture'})
    assert client.get('/api/orqevia/knowledge/documents',headers={'X-ORQEVIA-Owner':'forged'}).status_code==200
    assert len(recorded)==1 and recorded[0].url.host=='host.docker.internal'
    monkeypatch.setenv('ORQEVIA_LOCAL_INTELLIGENCE_URL','http://knowledge:8150')
    assert client.get('/api/orqevia/knowledge/documents').status_code==200
    assert len(recorded)==2 and recorded[1].url.host=='knowledge'
    for target in ('', 'http://evil.invalid'):
        monkeypatch.setenv('ORQEVIA_LOCAL_INTELLIGENCE_URL',target)
        assert client.get('/api/orqevia/knowledge/documents').status_code==503
        assert len(recorded)==2

def test_open_access_owner_matches_configured_private_service_identity(monkeypatch):
    from types import SimpleNamespace
    from app import local_knowledge_bridge as bridge
    monkeypatch.setenv('ORQEVIA_OPEN_ACCESS','1')
    monkeypatch.setenv('ORQEVIA_PWA_OWNER_ACCOUNT_ID','owner:fixture')
    monkeypatch.setattr(bridge.existing,'access',lambda req,mutation: bridge.open_access.OPEN_OWNER_ID)
    monkeypatch.setattr(bridge.existing,'client_policy',lambda actor:{
        'role':'OWNER','owner_account_id':bridge.open_access.OPEN_ACCOUNT_ID})
    request=SimpleNamespace(cookies={})
    actor,owner=bridge.identity(request)
    assert actor==bridge.open_access.OPEN_OWNER_ID
    assert owner==hashlib.sha256(b'owner:fixture').hexdigest()

def test_private_bridge_denies_member_and_anonymous_even_for_catalogue(monkeypatch):
    from app import local_knowledge_bridge as bridge
    from app import orqevia_bridge as existing
    monkeypatch.setenv('ORQEVIA_PWA_ORIGIN','https://abex.test')
    app=FastAPI();app.include_router(bridge.router)
    anon=TestClient(app,base_url='https://abex.test')
    assert anon.get('/api/orqevia/knowledge/documents').status_code==401
    monkeypatch.setattr(existing.pwa_sessions,'require_session',lambda req:{'clientId':'pwa:member','role':'MEMBER','ownerAccountId':'owner:fixture'})
    member=TestClient(app,base_url='https://abex.test',cookies={existing.pwa_sessions.COOKIE:'fixture'})
    assert member.get('/api/orqevia/knowledge/documents').status_code==403
    assert member.post('/api/orqevia/knowledge/answer',json={'question':'private'},headers={'Origin':'https://abex.test','X-ORQEVIA-PWA':'1'}).status_code==403

def test_private_bridge_rejects_caller_fabricated_geospatial_evidence(monkeypatch):
    from app import local_knowledge_bridge as bridge
    monkeypatch.setenv('ORQEVIA_SPINE_TOKEN','fixture-existing-authority-token')
    monkeypatch.setattr(bridge,'identity',lambda req:('fixture','f'*64))
    app=FastAPI();app.include_router(bridge.router)
    client=TestClient(app,base_url='https://abex.test')
    response=client.post('/api/orqevia/knowledge/answer',json={'question':'x','observations':[{'source':'USGS','magnitude':99}]})
    assert response.status_code==422


@pytest.mark.parametrize("raw,expected", [
    (b'{"models":[{"model":"fixture","digest":"abc"}]}', "MODEL_INSTALLED"),
    (b'{"models":[]}', "MODEL_UNAVAILABLE"),
    (b'{"models":[42]}', "UNAVAILABLE"),
    (b'{"models":[{"name":"fixture"},{"name":"fixture"}]}', "UNAVAILABLE"),
    (b'{"models":[],"models":[]}', "UNAVAILABLE"),
    (b' ' * 1048577, "UNAVAILABLE"),
])
def test_knowledge_health_uses_bounded_canonical_model_observation(monkeypatch, raw, expected):
    import io
    from types import SimpleNamespace
    from app import local_knowledge_service as service

    monkeypatch.setattr(service, "ENGINE", SimpleNamespace(health=lambda: {"index": {"status": "READY"}}, last_error=None))
    monkeypatch.setattr(service, "GENERATION_MODEL", "fixture")
    monkeypatch.setenv("ORQEVIA_LOCAL_GENERATION_URL", "http://127.0.0.1:11434")

    def opener(*handlers):
        assert handlers[0].proxies == {}
        def open_response(request, timeout):
            assert request.full_url == "http://127.0.0.1:11434/api/tags" and timeout == 3
            response = io.BytesIO(raw)
            response.status = 200
            return response
        return SimpleNamespace(open=open_response)

    monkeypatch.setattr("urllib.request.build_opener", opener)
    state = service.health()
    assert state["generation"]["status"] == expected
    assert state["index"] == {"status": "READY"}


def test_knowledge_health_invalid_generation_target_preserves_index(monkeypatch):
    from types import SimpleNamespace
    from app import local_knowledge_service as service

    monkeypatch.setattr(service, "ENGINE", SimpleNamespace(health=lambda: {"index": {"status": "READY"}}, last_error=None))
    monkeypatch.setenv("ORQEVIA_LOCAL_GENERATION_URL", "https://example.invalid")
    monkeypatch.setattr("urllib.request.build_opener", lambda *args: pytest.fail("must not connect"))
    state = service.health()
    assert state["generation"] == {"status": "UNAVAILABLE"}
    assert state["index"] == {"status": "READY"}


def test_shared_upload_uses_canonical_atomic_writer_and_preserves_existing_bytes(tmp_path, monkeypatch):
    from app import local_knowledge

    root = tmp_path / 'documents'
    raw = b'Immutable parser input.'
    digest = sha(raw)
    target = root / 'uploads' / (digest + '.txt')
    calls = []
    writer = local_knowledge.atomic_write_bytes

    def track(path, data):
        calls.append((path, data))
        writer(path, data)

    monkeypatch.setattr(local_knowledge, 'atomic_write_bytes', track)
    local_knowledge.preserve_upload(root, target, raw, digest)
    local_knowledge.preserve_upload(root, target, raw, digest)
    assert calls == [(target, raw)]
    assert target.read_bytes() == raw

    target.write_bytes(b'preserved but corrupted')
    with pytest.raises(ValueError, match='Preserved upload integrity mismatch'):
        local_knowledge.preserve_upload(root, target, raw, digest)
    assert target.read_bytes() == b'preserved but corrupted'
    assert calls == [(target, raw)]
    assert not list(target.parent.glob('*.pending'))


def test_shared_upload_denies_nested_owner_symlink(tmp_path):
    from app.local_knowledge import preserve_upload

    root = tmp_path / 'documents'
    namespace = root / 'postgres-uploads'
    namespace.mkdir(parents=True)
    outside = tmp_path / 'foreign-owner'
    outside.mkdir()
    owner = namespace / ('a' * 64)
    try:
        owner.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip('Directory symlinks are unavailable on this OS')
    raw = b'Private parser input.'
    with pytest.raises(ValueError, match='not a regular private path'):
        preserve_upload(root, owner / (sha(raw) + '.txt'), raw, sha(raw))
    assert not list(outside.iterdir())


def test_document_current_selection_sql_predicate_matches_local_fixture(tmp_path):
    """Run the actual SQL selection against SQLite syntax equivalents.

    This exercises ordered current-revision and explicit owner predicates only.
    It is not PostgreSQL, pgvector, migration, or row-level-security evidence.
    """
    import sqlite3
    from app.local_knowledge import document_revision_id, unchanged_document
    from app.postgres_intelligence import PostgresKnowledgeEngine

    owner = 'a' * 64
    other = 'b' * 64
    first, revised, independent, legacy_current = map(sha, (b'A', b'B', b'C', b'D'))
    rows = [
        (owner, 'alpha.txt', 1, first, None),
        (owner, 'alpha.txt', 2, document_revision_id('alpha.txt', 2, revised), revised),
        (owner, 'beta.txt', 1, document_revision_id('beta.txt', 1, first), first),
        (owner, 'beta.txt', 2, document_revision_id('beta.txt', 2, independent), independent),
        (owner, 'zeta.txt', 1, document_revision_id('zeta.txt', 1, revised), revised),
        (owner, 'legacy.txt', 1, legacy_current, None),
        (other, 'foreign.txt', 1, document_revision_id('foreign.txt', 1, first), first),
    ]
    docs = [
        dict(source=source, version=version, document_id=identity, sha256=digest or identity)
        for row_owner, source, version, identity, digest in rows if row_owner == owner
    ]
    backend = PostgresKnowledgeEngine(tmp_path, owner=owner, database=object())

    with sqlite3.connect(':memory:') as conn:
        conn.row_factory = sqlite3.Row
        conn.create_collation('C', lambda a, b: (a > b) - (a < b))
        conn.execute("ATTACH DATABASE ':memory:' AS orqevia")
        conn.execute('''CREATE TABLE orqevia.document_versions(
            owner_id TEXT, source TEXT, version INTEGER, document_id TEXT, content_sha256 TEXT)''')
        conn.executemany('INSERT INTO orqevia.document_versions VALUES(?,?,?,?,?)', rows)

        class SyntaxAdapter:
            def execute(self, sql, parameters):
                return conn.execute(sql.replace('%s', '?'), parameters)

        alpha_current = document_revision_id('alpha.txt', 2, revised)
        beta_current = document_revision_id('beta.txt', 2, independent)
        cases = [
            ('alpha.txt', first, None), ('alpha.txt', revised, alpha_current),
            ('alpha.txt', independent, None), ('beta.txt', first, None),
            ('beta.txt', revised, None), ('beta.txt', independent, beta_current),
            ('unknown.txt', first, None), ('unknown.txt', revised, alpha_current),
            ('unknown.txt', independent, beta_current), ('foreign.txt', first, None),
            ('foreign.txt', revised, alpha_current), ('foreign.txt', independent, beta_current),
            ('legacy.txt', legacy_current, legacy_current),
            ('unknown.txt', legacy_current, legacy_current),
            ('legacy.txt', revised, None),
        ]
        for name, digest, expected in cases:
            local = unchanged_document(docs, name, digest)
            remote = backend._unchanged_document(SyntaxAdapter(), name, digest)
            assert (local['document_id'] if local else None) == expected, (name, digest)
            assert (remote['document_id'] if remote else None) == expected, (name, digest)

def test_shared_upload_atomic_failure_does_not_publish_partial_input(tmp_path, monkeypatch):
    from app import atomic_json
    from app.local_knowledge import preserve_upload

    root = tmp_path / 'documents'
    raw = b'Parser input with simulated write failure.'
    digest = sha(raw)
    target = root / 'uploads' / (digest + '.txt')

    def fail(_):
        raise OSError('controlled fsync failure')

    monkeypatch.setattr(atomic_json.os, 'fsync', fail)
    with pytest.raises(OSError, match='controlled fsync failure'):
        preserve_upload(root, target, raw, digest)
    assert not target.exists()
    assert not list(target.parent.glob('*.pending'))


def test_revision_bindings_reject_misattribution_and_preserve_legacy_aliases():
    from copy import deepcopy
    from app.local_knowledge import document_revision_id, validate_document_bindings

    raw = b'Alpha fixture.'
    digest = sha(raw)
    restored = document_revision_id('alpha.txt', 2, digest)
    docs = [
        dict(document_id=digest, source='alpha.txt', version=1, sha256=digest),
        # A preserved V2 index can hold the same bytes under a different name.
        dict(document_id=digest, source='legacy-copy.txt', version=1, sha256=digest),
        dict(document_id=restored, source='alpha.txt', version=2, sha256=digest),
    ]
    records = [
        dict(document_id=digest, source='alpha.txt', document_version=1, text=raw.decode(), sha256=digest),
        dict(document_id=digest, source='legacy-copy.txt', document_version=1, text=raw.decode(), sha256=digest),
        dict(document_id=restored, source='alpha.txt', document_version=2, text=raw.decode(), sha256=digest),
    ]
    validate_document_bindings(docs, records)
    # Legacy version-2 content-addressed IDs also remain readable.
    old_revision = b'Alpha legacy revision.'
    old_digest = sha(old_revision)
    legacy_docs = docs[:2] + [dict(document_id=old_digest, source='alpha.txt', version=2, sha256=old_digest)]
    legacy_records = records[:2] + [dict(document_id=old_digest, source='alpha.txt', document_version=2,
                                         text=old_revision.decode(), sha256=old_digest)]
    validate_document_bindings(legacy_docs, legacy_records)
    for key, value in [('source', 'legacy-copy.txt'), ('document_version', 1),
                       ('document_id', digest), ('sha256', '0' * 64),
                       ('document_version', True), ('text', []), ('document_id', [])]:
        corrupt = deepcopy(records)
        corrupt[2][key] = value
        with pytest.raises(ValueError, match='Chunk provenance/integrity binding failed'):
            validate_document_bindings(docs, corrupt)
    for key, value in [('sha256', '0' * 64), ('version', 3), ('source', 'other.txt'),
                       ('version', True), ('version', 0), ('source', ''), ('document_id', [])]:
        corrupt = deepcopy(docs)
        corrupt[2][key] = value
        with pytest.raises(ValueError, match='Document revision provenance/integrity binding failed'):
            validate_document_bindings(corrupt, records)
    with pytest.raises(ValueError, match='Document revision provenance/integrity binding failed'):
        validate_document_bindings(docs + [docs[-1]], records)



@pytest.mark.parametrize("kind", ["wrong_digest", "wrong_name", "unsupported_suffix", "parent_escape"])
def test_preserve_upload_rejects_invalid_identity_or_path(tmp_path, kind):
    from app.local_knowledge import preserve_upload
    root = tmp_path / "documents"
    root.mkdir()
    raw = b"immutable input"
    digest = sha(raw)
    target = root / (digest + ".txt")
    if kind == "wrong_digest":
        digest = "a" * 64
        target = root / (digest + ".txt")
    elif kind == "wrong_name":
        target = root / ("b" * 64 + ".txt")
    elif kind == "unsupported_suffix":
        target = root / (digest + ".exe")
    else:
        target = root / ".." / (digest + ".txt")
    with pytest.raises(ValueError, match="identity mismatch|private path"):
        preserve_upload(root, target, raw, digest)
    assert not list(root.iterdir())
    assert not (tmp_path / (digest + ".txt")).exists()
