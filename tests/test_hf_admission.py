"""No HF credential or external request is needed for admission tests."""
import pytest

from app.compute_queue_api import SubmitJob
from app.hf_admission import require_hf_admission, require_hf_fallback_policy, require_hf_task_scope
from app.provider_runtime import ProviderFailure


ENTRY = {
    'id': 'hf-fixture', 'provider_kind': 'huggingface', 'enabled': True,
    'qualification_status': 'QUALIFIED', 'input_usd_million': '0.10',
    'output_usd_million': '0.50', 'output_tokens': 64,
}
JOB = {
    'preferred_provider': 'hf-fixture', 'allow_cloud': 1,
    'data_classification': 'CLOUD_PERMITTED', 'prompt': 'Synthetic greeting',
    'estimated_cost_usd': .0001, 'max_cost_usd': .0001,
}


def test_explicit_hf_route_remains_retired_even_with_legacy_reservation():
    with pytest.raises(ProviderFailure, match='EXTERNAL_PROVIDER_EXECUTION_RETIRED') as failure:
        require_hf_admission(ENTRY, JOB, 'hf-fixture')
    assert failure.value.pre_execution
    assert SubmitJob(agent='a10', prompt='Synthetic greeting', preferred_provider='hf-fixture').preferred_provider == 'hf-fixture'


@pytest.mark.parametrize('change', [
    {'allow_cloud': 0}, {'data_classification': 'LOCAL_ONLY'},
    {'prompt': 'password=private-fixture'}, {'estimated_cost_usd': 0},
    {'max_cost_usd': 100}, {'estimated_cost_usd': float('nan')},
])
def test_retirement_is_independent_of_legacy_inputs(change):
    with pytest.raises(ProviderFailure, match='EXTERNAL_PROVIDER_EXECUTION_RETIRED') as failure:
        require_hf_admission(ENTRY, {**JOB, **change}, 'hf-fixture')
    assert failure.value.pre_execution and 'private-fixture' not in str(failure.value)






def fallback_entry():
    return {**ENTRY, 'fallback_ids': ['hf-alternate'], 'hf_fallback_policy': {
        'version': 'hf-fallback.v1', 'allowed_provider_ids': ['hf-alternate'],
        'allow_non_hf': False}}


def test_versioned_historical_fallback_metadata_is_bounded():
    primary = fallback_entry()
    alternate = {**ENTRY, 'id': 'hf-alternate'}
    assert require_hf_fallback_policy(primary, JOB, alternate)['allowed_provider_ids'] == ['hf-alternate']
    with pytest.raises(ProviderFailure, match='HF_FALLBACK_NOT_PERMITTED'):
        require_hf_fallback_policy(primary, JOB, {**alternate, 'id': 'other-hf'})


@pytest.mark.parametrize('change', [
    {'version': 'unknown'}, {'allowed_provider_ids': ['unrelated']},
    {'allowed_provider_ids': 'hf-alternate'}, {'allow_non_hf': 'false'},
    {'allow_non_hf': 1}, {'extra_permission': True},
])
def test_fallback_consent_malformed_or_mismatched_fails_closed(change):
    primary = fallback_entry()
    primary['hf_fallback_policy'] = {**primary['hf_fallback_policy'], **change}
    with pytest.raises(ProviderFailure, match='HF_FALLBACK_POLICY_INVALID'):
        require_hf_fallback_policy(primary, JOB)


def test_non_hf_fallback_requires_separate_literal_consent():
    primary = fallback_entry()
    target = {'id': 'hf-alternate', 'provider_kind': 'chat_completions'}
    with pytest.raises(ProviderFailure, match='HF_NON_HF_FALLBACK_NOT_PERMITTED'):
        require_hf_fallback_policy(primary, JOB, target)
    primary['hf_fallback_policy']['allow_non_hf'] = True
    assert require_hf_fallback_policy(primary, JOB, target)['allow_non_hf'] is True


def test_historical_fallback_metadata_preserves_locality_and_explicit_selection():
    primary = fallback_entry()
    for job, code in (({**JOB, 'preferred_provider': 'unrelated'}, 'HF_EXPLICIT_SELECTION_REQUIRED'),
                      ({**JOB, 'allow_cloud': 0}, 'HF_EXPLICIT_SELECTION_REQUIRED'),
                      ({**JOB, 'data_classification': 'LOCAL_ONLY'}, 'DATA_LOCALITY')):
        with pytest.raises(ProviderFailure, match=code):
            require_hf_fallback_policy(primary, job)








def test_explicit_hf_task_scope_accepts_only_the_selected_class():
    entry = {**ENTRY, 'allowed_task_classes': ['classification']}
    assert require_hf_task_scope(entry, {**JOB, 'task_class': 'classification'}) is None
    for task_class in ('auto', 'conversation', 'coding', None):
        with pytest.raises(ProviderFailure, match='PROVIDER_UNQUALIFIED') as failure:
            require_hf_task_scope(entry, {**JOB, 'task_class': task_class})
        assert failure.value.pre_execution is True
    with pytest.raises(ProviderFailure, match='PROVIDER_UNQUALIFIED'):
        require_hf_task_scope(entry, JOB)


@pytest.mark.parametrize('scope', [None, [], 'classification', {},
    ['classification', 'classification'], ['unknown-task-class'],
    ['classification', False], [1]])
def test_malformed_explicit_hf_task_scope_fails_closed(scope):
    with pytest.raises(ProviderFailure, match='PROVIDER_UNQUALIFIED') as failure:
        require_hf_task_scope({**ENTRY, 'allowed_task_classes': scope},
                             {**JOB, 'task_class': 'classification'})
    assert failure.value.pre_execution is True


def test_historical_alternate_and_primary_scope_are_independent():
    for allowed in ('classification', 'conversation'):
        entry = {**ENTRY, 'allowed_task_classes': [allowed]}
        require_hf_task_scope(entry, {**JOB, 'task_class': allowed})
        with pytest.raises(ProviderFailure, match='PROVIDER_UNQUALIFIED'):
            require_hf_task_scope(entry, {**JOB, 'task_class': 'coding'})




