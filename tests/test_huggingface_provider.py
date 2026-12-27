import asyncio
import json
from pathlib import Path

import pytest

from app.cloud_execution import adapter_for
from app.compute_catalog import load_catalog
from app.compute_queue_api import SubmitJob
from app.provider_runtime import HuggingFaceProvider, ModelSpec, ProviderFailure, complete
from app.settings import PrimeSettings


MODEL = ModelSpec('openai/gpt-oss-20b:groq', 'hf-chat-candidate', 'MINI', 4096, 64)


def test_submit_job_preserves_declared_task_class():
    body = SubmitJob(
        agent='a01',
        prompt='Reply with exactly READY.',
        allow_cloud=True,
        data_classification='CLOUD_PERMITTED',
        task_class='classification',
        max_cost_usd=0.01,
    )
    assert body.model_dump()['task_class'] == 'classification'


def test_infinite_model_residency_is_serialized_as_numeric_keep_alive(monkeypatch):
    monkeypatch.setenv('ORQEVIA_MODEL_KEEP_ALIVE', '-1')
    assert PrimeSettings.from_env().keep_alive == -1
    monkeypatch.setenv('ORQEVIA_MODEL_KEEP_ALIVE', '10m')
    assert PrimeSettings.from_env().keep_alive == '10m'


def test_active_external_catalog_is_qualified_pinned_and_secret_free():
    path = Path(__file__).resolve().parents[1] / 'config' / 'provider-catalog.active.json'
    entries = load_catalog(path)
    assert len(entries) == 1
    entry = entries[0]
    assert entry['id'] == 'hf-gemma-nano'
    assert entry['enabled'] is False
    assert entry['location'] == 'cloud'
    assert entry['provider_kind'] == 'huggingface'
    assert entry['qualification_status'] in {'QUALIFIED', 'DISABLED', 'UNQUALIFIED'}
    assert entry['allowed_task_classes'] == ['classification']
    assert entry['model'] == 'google/gemma-3-4b-it:deepinfra'
    assert entry['endpoint'] == HuggingFaceProvider.ENDPOINT
    assert entry['secret_ref'] == 'file:HF_TOKEN'
    assert not any(key in entry for key in ('api_key', 'secret', 'credential', 'password', 'token'))




def test_huggingface_request_shape_is_pinned_without_execution():
    provider = HuggingFaceProvider(secret_resolver=lambda _: pytest.fail('secret lookup'))
    messages = [{'role': 'user', 'content': 'Count three services'}]
    assert provider.request_body(MODEL, messages, 16) == {'model': MODEL.name, 'messages': messages,
        'stream': True, 'stream_options': {'include_usage': True}, 'max_tokens': 16}


def test_huggingface_rejects_unpinned_request_shape():
    provider = HuggingFaceProvider(secret_resolver=lambda _: pytest.fail('secret lookup'))
    unpinned = ModelSpec('openai/gpt-oss-20b', 'candidate', 'MINI', 4096, 64)
    with pytest.raises(ProviderFailure, match='MODEL_PROVIDER_UNPINNED'):
        provider.request_body(unpinned, [], 16)


def test_huggingface_readiness_does_not_resolve_credentials():
    provider = HuggingFaceProvider(secret_resolver=lambda _: pytest.fail('secret lookup'))
    assert provider.health() == {'readiness': 'POLICY_BLOCKED', 'provider_health': 'UNMEASURED',
                                 'network_probe_performed': False}
    with pytest.raises(ProviderFailure, match='EXTERNAL_PROVIDER_EXECUTION_RETIRED'):
        asyncio.run(complete(provider, MODEL, [], output_tokens=16))


def test_catalog_requires_fixed_endpoint_token_pin_and_qualification(tmp_path):
    path = tmp_path / 'catalog.json'
    entry = {'id': 'hf-test', 'provider_kind': 'huggingface', 'enabled': False,
             'qualification_status': 'UNMEASURED', 'location': 'cloud', 'tier': 'MINI',
             'model': MODEL.name, 'endpoint': HuggingFaceProvider.ENDPOINT,
             'secret_ref': 'env:HF_TOKEN', 'context_tokens': 4096, 'output_tokens': 64}

    def load(value):
        path.write_text(json.dumps({'models': [value]}))
        return load_catalog(path)

    assert load(entry)[0]['enabled'] is False
    for change in ({'endpoint': 'https://other.invalid/chat'},
                   {'secret_ref': 'env:OTHER_TOKEN'}, {'model': 'openai/gpt-oss-20b'}):
        with pytest.raises(ValueError):
            load({**entry, **change})
    assert load({**entry, 'enabled': True, 'qualification_status': 'QUALIFIED'})[0]['enabled'] is False
    qualified = {**entry, 'enabled': True, 'qualification_status': 'QUALIFIED',
                 'input_usd_million': '0.1', 'output_usd_million': '0.5'}
    assert load({**qualified, 'input_usd_million': 'NaN'})[0]['enabled'] is False
    assert load(qualified)[0]['provider_kind'] == 'huggingface'
    assert isinstance(adapter_for(qualified), HuggingFaceProvider)






