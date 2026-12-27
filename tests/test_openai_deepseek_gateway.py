"""Offline provider identity, pure request shape, and retired execution boundaries."""
import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
import pytest
from app.provider_runtime import ModelSpec, ProviderFailure, complete, complete_with_fallback
from app.openai_deepseek_providers import OpenAIResponsesProvider, DeepSeekChatProvider
from app.qwen_china_provider import QwenChinaChatProvider
from app.kimi_china_provider import KimiChinaChatProvider
from app.glm_china_provider import GLMChinaChatProvider
from app.compute_catalog import load_catalog
from app.cloud_execution import adapter_for, require_text_admission
from app.job_queue import JobQueue, QueuePolicy
from app.outcome_metrics import OutcomeMetrics
from app.provider_usage import usage_projection

MODEL = ModelSpec('explicit-fixture-model', 'fixture', 'MINI', 8192, 128)
ADAPTERS = [(OpenAIResponsesProvider, 'openai_responses', 'max_output_tokens'),
            (DeepSeekChatProvider, 'deepseek_chat', 'max_tokens'),
            (QwenChinaChatProvider, 'qwen_china_chat', 'max_tokens'),
            (KimiChinaChatProvider, 'kimi_china_chat', 'max_completion_tokens'),
            (GLMChinaChatProvider, 'glm_china_chat', 'max_tokens')]

@pytest.mark.parametrize('cls,kind,limit_key', ADAPTERS)
def test_pinned_adapter_never_dispatches_or_reads_credentials(cls, kind, limit_key, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail('retired adapter accessed an external dependency')
    provider = cls(secret_resolver=forbidden, transport=forbidden)
    messages = [{'role':'user','content':'public fixture'}]
    body = provider.request_body(MODEL, messages, 16)
    assert body[limit_key] == 16 and body['model'] == MODEL.name and body['stream'] is True
    assert body['input' if cls is OpenAIResponsesProvider else 'messages'] == messages
    assert 'tools' not in body
    assert provider.health()['readiness'] == 'POLICY_BLOCKED'
    for flags in ({'ORQEVIA_LOCAL_ONLY':'0','ORQEVIA_CHINA_CLOUD':'1'},
                  {'ORQEVIA_LOCAL_ONLY':'1','ORQEVIA_CHINA_CLOUD':'0'}):
        for key, value in flags.items():
            monkeypatch.setenv(key,value)
        with pytest.raises(ProviderFailure, match='EXTERNAL_PROVIDER_EXECUTION_RETIRED') as error:
            asyncio.run(complete(provider, MODEL, messages, output_tokens=16, max_retries=2))
        assert error.value.pre_execution

@pytest.mark.parametrize('cls,kind,limit_key', ADAPTERS)
def test_catalog_pins_identity_and_disables_all_external_entries(cls, kind, limit_key, tmp_path):
    entry = dict(id='fixture',provider_kind=kind,tier='MINI',location='cloud',model=MODEL.name,
        endpoint=cls.ENDPOINT,secret_ref=cls.SECRET_REF,enabled=True,qualification_status='QUALIFIED',
        capabilities=['text_generation'],context_tokens=8192,output_tokens=128)
    path = tmp_path/'catalog.json'
    def load(value):
        path.write_text(json.dumps({'models':[value]}))
        return load_catalog(path)
    assert load(entry)[0]['enabled'] is False
    assert isinstance(adapter_for(entry),cls)
    for field,value in [('secret_ref','env:HF_TOKEN'),('endpoint','https://fixture.invalid/'),
                        ('capabilities',['tools'])]:
        with pytest.raises(ValueError):
            load({**entry,field:value})
    with pytest.raises(ValueError):
        adapter_for({**entry,'secret_ref':'env:OTHER_PROVIDER_KEY'})
    for job in ({'response_format':'strict_json'},{'model_role':'embedding'}):
        with pytest.raises(ProviderFailure,match='UNSUPPORTED_CAPABILITY'):
            require_text_admission(entry,job)

@pytest.mark.parametrize('event,code', [
    ({'type':'response.incomplete'},'OUTPUT_BUDGET_EXHAUSTED'),
    ({'type':'response.failed'},'PROVIDER_STREAM_FAILURE'),
    ({'type':'response.completed','response':{'status':'completed','output':[],'error':{'code':'fault'}}},'PROVIDER_STREAM_FAILURE'),
    ({'type':'response.output_item.added','item':{'type':'function_call'}},'UNSUPPORTED_COMPLETION'),
    ({'type':'response.completed','response':{'status':'failed','output':[]}},'MALFORMED_STREAM'),
    ({'type':'unexpected'},'UNSUPPORTED_STREAM_EVENT'),
])
def test_pure_responses_normalizer_rejects_unsupported_shapes(event,code):
    with pytest.raises(ProviderFailure,match=code):
        OpenAIResponsesProvider().normalize_stream_item(event)

@pytest.mark.parametrize('cls,field', [(DeepSeekChatProvider,'prompt_cache_hit_tokens'),(KimiChinaChatProvider,'cached_tokens')])
def test_historical_cache_usage_normalization_requires_consistent_metadata(cls,field):
    provider=cls()
    assert provider.normalize_stream_item({'usage':{field:4}})['usage']['prompt_tokens_details']=={'cached_tokens':4}
    with pytest.raises(ProviderFailure,match='INVALID_USAGE'):
        provider.normalize_stream_item({'usage':{field:4,'prompt_tokens_details':{'cached_tokens':3}}})

def test_retired_primary_cannot_replay_to_alternate():
    def forbidden(*args):
        pytest.fail('retired provider credential lookup')
    primary=OpenAIResponsesProvider(secret_resolver=forbidden)
    class Alternate:
        async def stream(self,*args):
            pytest.fail('retirement must not trigger fallback')
            yield
    with pytest.raises(ProviderFailure, match='EXTERNAL_PROVIDER_EXECUTION_RETIRED'):
        asyncio.run(complete_with_fallback([(primary,MODEL),(Alternate(),MODEL)],[],
            authorize_candidate=lambda *args:True,output_tokens=16,max_retries=2))

def test_queue_idempotency_persists_and_conflicting_payload_rejected(tmp_path):
    path=tmp_path/'queue.db';queue=JobQueue(path)
    request={'agent':'a17','prompt':'public fixture','idempotency_key':'fixture-id-1'}
    first=queue.submit(**request)
    assert JobQueue(path).submit(**request)['id']==first['id']
    with pytest.raises(ValueError,match='conflicts'):queue.submit(**{**request,'prompt':'changed fixture'})
    assert len(queue.list())==1
    assert queue.submit(**{**request,'agent':'a18'})['id']!=first['id']


def test_concurrent_duplicate_submission_is_one_durable_job(tmp_path):
    path=tmp_path/'queue.db';queues=[JobQueue(path),JobQueue(path)]
    def submit(index):return queues[index%2].submit(agent='a17',prompt='public fixture',idempotency_key='concurrent-key')['id']
    with ThreadPoolExecutor(max_workers=4) as pool:ids=list(pool.map(submit,range(12)))
    assert len(set(ids))==1 and len(queues[0].list())==1


def test_usage_projection_is_21_scoped_read_only_and_unknown_safe(tmp_path):
    path=tmp_path/'missing.db';policy=QueuePolicy()
    empty=usage_projection(path,policy,evidence_scope='MOCK_CONTRACT_FIXTURES')
    assert not path.exists() and len(empty['agents'])==21
    assert all(x['tokens'] is None and 'provider_balance_usd' not in x for x in empty['agents'])
    metrics=OutcomeMetrics(path)
    metrics.record(attempt_id='fixture-1',task_id='fixture-task',task_class='conversation',tier='MINI',seconds=1,input_tokens=10,output_tokens=2,cost=.000024,agent_id='a17',provider='fixture-route',success=True)
    report=usage_projection(path,policy,evidence_scope='MOCK_CONTRACT_FIXTURES')
    row=next(x for x in report['agents'] if x['agent']=='a17')
    assert row['tokens']==12 and 'estimated_cost_usd' not in row and 'balance_state' not in row
    metrics.record(attempt_id='fixture-2',task_id='fixture-task-2',task_class='conversation',tier='MINI',seconds=1,agent_id='a17',provider='fixture-route',success=False)
    report=usage_projection(path,policy,evidence_scope='MOCK_CONTRACT_FIXTURES')
    row=next(x for x in report['agents'] if x['agent']=='a17')
    assert row['tokens'] is None and 'estimated_cost_usd' not in row
    assert row['missing_usage_attempts']==1 and row['quota']['per_agent_concurrency']==policy.per_agent_concurrency
    assert 'billing_verified' not in report and report['provider_probe_performed'] is False


def test_usage_route_requires_existing_auth_and_never_probes_providers(tmp_path,monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import compute_queue_api as api
    monkeypatch.setenv('ORQEVIA_SPINE_TOKEN','fixture-owner')
    monkeypatch.setattr(api,'DATA',tmp_path)
    app=FastAPI();app.include_router(api.router)
    with TestClient(app) as client:
        assert client.get('/api/compute-queue/providers/usage').status_code==401
        response=client.get('/api/compute-queue/providers/usage',headers={'Authorization':'Bearer fixture-owner'})
    assert response.status_code==200 and len(response.json()['agents'])==21
    assert not (tmp_path/'compute-ledger.db').exists()
    assert 'fixture-owner' not in response.text and response.json()['provider_probe_performed'] is False

@pytest.mark.parametrize('cls,kind,limit_key', ADAPTERS)
def test_pinned_vendor_secret_never_routes_to_generic_adapter(cls,kind,limit_key,tmp_path):
    entry=dict(id='generic',provider_kind='chat_completions',tier='MINI',location='cloud',
        model=MODEL.name,endpoint='https://fixture.invalid/chat',secret_ref=cls.SECRET_REF,
        enabled=True,context_tokens=8192,output_tokens=128)
    with pytest.raises(ProviderFailure,match='CREDENTIAL_SCOPE_DENIED'):
        adapter_for(entry)
    path=tmp_path/'catalog.json'
    path.write_text(json.dumps({'models':[entry]}))
    with pytest.raises(ValueError,match='credential'):
        load_catalog(path)
