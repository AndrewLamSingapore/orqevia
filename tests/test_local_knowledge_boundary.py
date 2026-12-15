import hashlib
import json
from fastapi import FastAPI
from fastapi.testclient import TestClient
import httpx
import pytest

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
