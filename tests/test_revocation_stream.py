import asyncio
from contextlib import asynccontextmanager
import json
from types import SimpleNamespace
import time

import pytest

from app.action_harness import ActionHarness,ActionEnvelopeIssuer,utcnow
from app import governed_stream


@pytest.mark.parametrize('change',['revoke','policy'])
def test_revocation_interrupts_stalled_stream_without_next_token(tmp_path,monkeypatch,change):
    key=b'isolated-stalled-stream-authority!'
    issuer=ActionEnvelopeIssuer(key)
    harness=ActionHarness(tmp_path/'harness.db',{issuer.key_id:key})
    envelope=issuer.issue(dict(tenant_id='personal',actor_id='a14',actor_type='reasoner',action='agent.infer',
        parameters={},context={},correlation_id='stall',idempotency_key='stall',schema_version='1.0.0',
        timestamp=utcnow().isoformat()),decision_id='stall',policy_version='harness-v0')
    assert harness.authorize(envelope).authorized
    assert harness.revalidate_for_execution(envelope).authorized
    closed=[]
    async def scenario():
        entered=asyncio.Event()
        class Response:
            def raise_for_status(self): pass
            async def aiter_lines(self):
                entered.set()
                await asyncio.Event().wait()
                yield ''
        class Client:
            def __init__(self,**kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self,*args): pass
            @asynccontextmanager
            async def stream(self,*args,**kwargs):
                try: yield Response()
                finally: closed.append(True)
        monkeypatch.setattr(governed_stream.httpx,'AsyncClient',Client)
        task=asyncio.create_task(governed_stream.infer(
            dict(harness_envelope=json.dumps(envelope),timeout_seconds=20,prompt='test'),SimpleNamespace(model='test'),
            settings=SimpleNamespace(ollama_base_url='http://unused',keep_alive='1m',context_tokens=32,max_output_tokens=8),
            harness=harness,validate=lambda job:None,capacity=lambda model:None,options=lambda:{}))
        await asyncio.wait_for(entered.wait(),1)
        start=time.perf_counter()
        if change=='revoke': harness.revoke(envelope['authorization']['lease_id'],reason='stop',revoked_by='test')
        else: harness.set_policy_version('changed')
        with pytest.raises(PermissionError): await asyncio.wait_for(task,1)
        assert time.perf_counter()-start<1
        assert closed==[True]
        assert not harness._revocation_listeners
    asyncio.run(scenario())


@pytest.mark.parametrize("denied", [False, True])
def test_governed_stream_checks_capacity_before_transport_and_pins_options(tmp_path, monkeypatch, denied):
    key = b'isolated-stream-capacity-fixture!'
    issuer = ActionEnvelopeIssuer(key)
    harness = ActionHarness(tmp_path / 'capacity.db', {issuer.key_id: key})
    envelope = issuer.issue(dict(tenant_id='personal', actor_id='a14', actor_type='reasoner',
        action='agent.infer', parameters={}, context={}, correlation_id='capacity',
        idempotency_key='capacity', schema_version='1.0.0', timestamp=utcnow().isoformat()),
        decision_id='capacity', policy_version='harness-v0')
    assert harness.authorize(envelope).authorized
    assert harness.revalidate_for_execution(envelope).authorized
    events = []
    settings = SimpleNamespace(ollama_base_url='http://unused', keep_alive='1m',
                               context_tokens=32, max_output_tokens=8)

    def capacity(model):
        assert model == 'fixture'
        events.append('capacity')
        if denied:
            raise PermissionError('capacity denied')

    def options():
        events.append('options')
        return {'num_ctx': 999, 'num_predict': 999, 'temperature': 0}

    class Response:
        def raise_for_status(self):
            pass

        async def aiter_lines(self):
            yield json.dumps({'message': {'content': 'ok'}, 'done': True,
                              'prompt_eval_count': False, 'eval_count': '3',
                              'load_duration': -1, 'eval_duration': 2**63})

    class Client:
        def __init__(self, **kwargs):
            events.append('client')

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        @asynccontextmanager
        async def stream(self, *args, **kwargs):
            events.append('dispatch')
            assert kwargs['json']['options'] == {'num_ctx': 32, 'num_predict': 8, 'temperature': 0}
            yield Response()

    monkeypatch.setattr(governed_stream.httpx, 'AsyncClient', Client)
    async def scenario():
        return await governed_stream.infer(
            dict(harness_envelope=json.dumps(envelope), timeout_seconds=20, prompt='test'),
            SimpleNamespace(model='fixture'), settings=settings, harness=harness,
            validate=lambda job: events.append('validate'), capacity=capacity, options=options)

    if denied:
        with pytest.raises(PermissionError, match='capacity denied'):
            asyncio.run(scenario())
        assert events == ['validate', 'capacity']
    else:
        result = asyncio.run(scenario())
        assert result['result'] == 'ok'
        assert all(result[field] is None for field in
                   ('input_tokens', 'output_tokens', 'model_load_ns', 'inference_ns'))
        assert events == ['validate', 'capacity', 'options', 'validate', 'client', 'dispatch',
                          'validate', 'capacity', 'validate']
    assert not harness._revocation_listeners
