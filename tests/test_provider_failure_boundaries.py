import asyncio
import pytest
from app.provider_runtime import (ModelSpec,Chunk,Usage,ProviderFailure,
    ChatCompletionProvider,complete,complete_with_fallback)

MODEL=ModelSpec('fixture','fixture','MINI',4096,64)




class Fixture:
    def __init__(self,code=None,pre=False,partial=False,usage=False):
        self.calls=0;self.code=code;self.pre=pre;self.partial=partial;self.usage=usage
    async def stream(self,*args):
        self.calls+=1
        if self.partial:yield Chunk(text='partial')
        if self.usage:yield Chunk(usage=Usage(2,0,0))
        if self.code:raise ProviderFailure(self.code,pre_execution=self.pre)
        yield Chunk(text='verified fixture response')
        yield Chunk(complete=True)

def test_preflight_fallback_rechecks_policy():
    first=Fixture('CREDENTIAL_UNAVAILABLE',True);second=Fixture();checks=[]
    result=asyncio.run(complete_with_fallback([(first,MODEL),(second,MODEL)],[],
        authorize_candidate=lambda *args:checks.append(args) or True,output_tokens=4))
    assert len(checks)==2 and second.calls==1
    assert result['fallback_failures']==[{'provider':'fixture','code':'CREDENTIAL_UNAVAILABLE'}]
    first=Fixture('CREDENTIAL_UNAVAILABLE',True);second=Fixture();checks=[]
    with pytest.raises(ProviderFailure,match='FALLBACK_POLICY_DENIED'):
        asyncio.run(complete_with_fallback([(first,MODEL),(second,MODEL)],[],
            authorize_candidate=lambda *args:checks.append(args) or len(checks)==1,output_tokens=4))
    assert second.calls==0

@pytest.mark.parametrize('code,pre,partial,usage',[
    ('PROVIDER_TRANSPORT_FAILURE',False,False,False),('PROVIDER_TIMEOUT',False,False,False),
    ('RATE_LIMIT',True,True,False),('RATE_LIMIT',True,False,True),
    ('CANCELLED',True,False,False),('CONTEXT_BUDGET_EXCEEDED',True,False,False)])
def test_ambiguous_or_partial_failure_never_falls_back(code,pre,partial,usage):
    first=Fixture(code,pre,partial,usage);second=Fixture()
    with pytest.raises(ProviderFailure):
        asyncio.run(complete_with_fallback([(first,MODEL),(second,MODEL)],[],authorize_candidate=lambda *a:True,output_tokens=4))
    assert second.calls==0


def test_malformed_generic_provider_chunk_is_sanitized():
    class Bad:
        async def stream(self,*args):yield {'text':'private raw'}
    with pytest.raises(ProviderFailure,match='MALFORMED_STREAM'):
        asyncio.run(complete(Bad(),MODEL,[],output_tokens=4))












@pytest.mark.parametrize('chunk,code',[(Chunk(text='x'*4_000_001),'STREAM_SIZE_EXCEEDED'),
    (Chunk(usage=Usage(1,5,0)),'OUTPUT_BUDGET_EXHAUSTED')])
def test_stream_cannot_exceed_output_bounds(chunk,code):
    class Excess:
        async def stream(self,*args):yield chunk
    with pytest.raises(ProviderFailure,match=code):
        asyncio.run(complete(Excess(),MODEL,[],output_tokens=4))


def test_retired_text_adapter_does_not_access_credentials_or_transport():
    def forbidden(*args, **kwargs):
        pytest.fail('retired text adapter accessed external dependency')
    adapter = ChatCompletionProvider('https://fixture.invalid/chat', 'fixture-ref',
        secret_resolver=forbidden, transport=forbidden)
    assert adapter.health() == {'readiness':'POLICY_BLOCKED','provider_health':'UNMEASURED',
        'network_probe_performed':False}
    with pytest.raises(ProviderFailure, match='EXTERNAL_PROVIDER_EXECUTION_RETIRED'):
        asyncio.run(complete(adapter, MODEL, [], output_tokens=4))
