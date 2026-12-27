"""Retired fallback cannot access credentials; legacy adapter identity stays isolated."""
import pytest
from app import cloud_execution
from app.provider_runtime import ProviderFailure
from types import SimpleNamespace

@pytest.mark.parametrize('ref', ['env:HF_TOKEN', 'file:HF_TOKEN'])
def test_direct_adapter_rejects_hf_secret_for_non_hf_provider(ref):
    with pytest.raises(ProviderFailure, match='HF_CREDENTIAL_SCOPE_DENIED'):
        cloud_execution.adapter_for({'provider_kind': 'chat_completions', 'secret_ref': ref,
                           'endpoint': 'https://alternate.invalid/chat'})

def test_retired_hf_chain_never_resolves_primary_or_alternate(monkeypatch, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail('retired fallback must not access catalog or credential adapter')
    monkeypatch.setattr(cloud_execution, 'load_catalog', forbidden)
    monkeypatch.setattr(cloud_execution, 'adapter_for', forbidden)
    job = {'preferred_provider': 'hf-primary', 'allow_cloud': True,
           'data_classification': 'CLOUD_PERMITTED', 'fallback_ids': ['alternate']}
    with pytest.raises(ProviderFailure, match='EXTERNAL_PROVIDER_EXECUTION_RETIRED') as error:
        cloud_execution.execute_cloud(job, SimpleNamespace(name='hf-primary'), tmp_path, lambda: False)
    assert error.value.pre_execution
