import asyncio
import pytest
from app.provider_runtime import ModelSpec,Usage,Chunk,ProviderTrace,complete,ProviderFailure
from app.compute_catalog import task_tier,choose,bounded_list_task
from app.tier_router import Tier
from app.secret_refs import resolve_secret,SecretUnavailable
from app.outcome_metrics import OutcomeMetrics

MODEL=ModelSpec('fixture-model','fixture','MINI',8192,128)
def test_quiet_stream_cancelled():
    class Quiet:
        async def stream(self,*args):
            await asyncio.sleep(10)
            yield None
    with pytest.raises(ProviderFailure,match='CANCELLED'):asyncio.run(complete(Quiet(),MODEL,[],output_tokens=16,cancelled=lambda:True))
def test_context_and_output_budget():
    with pytest.raises(ProviderFailure,match='CONTEXT_BUDGET'):asyncio.run(complete(None,MODEL,[{'content':'a'*9000}],output_tokens=16))
    with pytest.raises(ProviderFailure,match='OUTPUT_BUDGET'):asyncio.run(complete(None,MODEL,[],output_tokens=129))
def test_secret_reference(monkeypatch):
    monkeypatch.setenv('FIXTURE_KEY','fixture-only');assert resolve_secret('env:FIXTURE_KEY')=='fixture-only'
    with pytest.raises(SecretUnavailable):resolve_secret('literal-api-key')
def test_failed_nano_classes_require_sufficient_tier():
    assert task_tier('fix an unfamiliar repository')==Tier.FLAGSHIP
    assert task_tier('ordinary conversation')==Tier.MINI
    assert task_tier('classify these labels')==Tier.NANO
    cloud={'id':'x','tier':'FLAGSHIP','enabled':True,'location':'cloud'}
    assert choose([cloud],Tier.MINI,'LOCAL_ONLY','hello')==[]
def test_explicitly_bounded_short_lists_are_nano_without_lowering_complex_work():
    chinese='请用中文创建一份包含五项的家庭出行准备清单，并将结果保存为 Markdown 文件。'
    assert bounded_list_task(chinese)
    assert task_tier(chinese)==Tier.NANO
    assert task_tier('Create a five item release checklist')==Tier.NANO
    assert task_tier('Create a threat model with five items')==Tier.MINI
    assert not bounded_list_task('Create a general travel checklist')
def test_verified_outcome_technical_metrics(tmp_path):
    metrics=OutcomeMetrics(tmp_path/'compute-ledger.db')
    metrics.record(attempt_id='1',task_id='t',task_class='coding',tier='NANO',seconds=3,input_tokens=10,output_tokens=2,cost=.1,success=False)
    metrics.record(attempt_id='2',task_id='t',task_class='coding',tier='FLAGSHIP',seconds=5,input_tokens=20,output_tokens=4,cost=.2,verified=True,success=True,artifact_id='a',artifact_validation='PASS')
    r=metrics.summary('coding');assert r['verified_outcomes']==1 and r['tokens_per_verified_outcome']==36 and r['seconds_per_verified_outcome']==8
    assert r['verification_scope']=='TECHNICAL_ARTIFACT_ONLY'
    assert r['customer_accepted_outcomes'] is None and 'cost_per_customer_accepted_outcome' not in r
    assert 'cost_scope' not in r
    with pytest.raises(ValueError):metrics.record(attempt_id='3',task_id='t',task_class='coding',tier='NANO',seconds=1,verified=True)


@pytest.mark.parametrize("classification", ["CLOUD_PERMITTED", "LOCAL_ONLY", "SENSITIVE", "RESTRICTED"])
def test_measured_selection_excludes_all_external_entries_and_preserves_local_ranking(classification):
    local = {"id": "local", "tier": "MINI", "location": "local", "enabled": True, "expected_seconds": 3}
    second = {**local, "id": "local-second", "expected_seconds": 1}
    remote = {**local, "id": "remote", "location": "cloud", "expected_seconds": .1}
    disabled = {**local, "id": "disabled", "enabled": False}
    insufficient = {**local, "id": "insufficient", "tier": "NANO"}
    assert choose([remote, disabled, local, insufficient, second], Tier.MINI, classification, 'fixture') == [second, local]


class InMemoryProvider:
    def __init__(self, chunks, first_error=None):
        self.chunks, self.first_error, self.calls = chunks, first_error, 0

    async def stream(self, *args):
        self.calls += 1
        if self.calls == 1 and self.first_error:
            raise self.first_error
        for chunk in self.chunks:
            yield chunk

def test_generic_completion_preserves_observed_usage_and_trace_without_accounting():
    trace = ProviderTrace('req_fixture', 'resp_fixture', 'model-fixture')
    provider = InMemoryProvider([Chunk(text='ok', trace=trace), Chunk(usage=Usage(10,2,0)), Chunk(complete=True)])
    result = asyncio.run(complete(provider, MODEL, [], output_tokens=16))
    assert result['text'] == 'ok' and result['usage'] == Usage(10,2,0)
    assert result['provider_trace'] == vars(trace)
    assert not {'cost_usd','cost_basis','billing_status'} & result.keys()

@pytest.mark.parametrize('chunks,code', [
    ([Chunk(complete=True)], 'EMPTY_OR_INCOMPLETE_RESPONSE'),
    ([Chunk(text='ok')], 'EMPTY_OR_INCOMPLETE_RESPONSE'),
    ([{'text':'private'}], 'MALFORMED_STREAM'),
    ([Chunk(text='ok',trace=ProviderTrace(response_id='one')),
      Chunk(trace=ProviderTrace(response_id='two')),Chunk(complete=True)], 'PROVIDER_TRACE_CHANGED'),
])
def test_bad_generic_stream(chunks, code):
    with pytest.raises(ProviderFailure,match=code):
        asyncio.run(complete(InMemoryProvider(chunks),MODEL,[],output_tokens=16))

def test_missing_technical_usage_stays_unknown():
    result=asyncio.run(complete(InMemoryProvider([Chunk(text='ok'),Chunk(complete=True)]),MODEL,[],output_tokens=16))
    assert result['usage'].input_tokens is None and result['usage'].output_tokens is None
    assert result['provider_trace'] == vars(ProviderTrace())

def test_generic_retry_requires_explicit_pre_execution_failure():
    chunks=[Chunk(text='ok'),Chunk(complete=True)]
    safe=InMemoryProvider(chunks,ProviderFailure('RATE_LIMIT',retryable=True,pre_execution=True))
    assert asyncio.run(complete(safe,MODEL,[],output_tokens=16))['retries']==1 and safe.calls==2
    unsafe=InMemoryProvider(chunks,ProviderFailure('AUTHENTICATION'))
    with pytest.raises(ProviderFailure,match='AUTHENTICATION'):
        asyncio.run(complete(unsafe,MODEL,[],output_tokens=16))
    assert unsafe.calls==1
