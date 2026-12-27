import asyncio

import pytest

from app.hf_serverless import HFServerlessQA
from app.provider_runtime import ProviderFailure


CONTEXT = 'My name is Clara and I live in Berkeley.'
QUESTION = 'What is my name?'
SPAN = {'answer': 'Clara', 'score': .97, 'start': 11, 'end': 16}






@pytest.mark.parametrize('payload', [SPAN, [SPAN]])
def test_exact_source_span_is_not_quality_verification(payload):
    assert HFServerlessQA._answer_span(payload, CONTEXT) == {
        'answer': 'Clara', 'provider_score': .97, 'start': 11, 'end': 16}


@pytest.mark.parametrize('kwargs', [
    {'context': None}, {'context': ''}, {'question': []}, {'question': ' '},
    {'context': 'x' * 2049}, {'question': 'x' * 257}, {'context': '\ud800'},
    {'context': 'private\x00input'}, {'context': 'password=never-send'},
    {'data_classification': 'LOCAL_ONLY'}, {'data_classification': 'SENSITIVE'},
    {'timeout_seconds': 0}, {'timeout_seconds': True}, {'timeout_seconds': 31},
    {'timeout_seconds': float('nan')},
])
def test_input_budget_locality_timeout_before_credential_or_network(kwargs):
    values = dict(context=CONTEXT, question=QUESTION, data_classification='CLOUD_PERMITTED')
    with pytest.raises(ProviderFailure) as failure:
        HFServerlessQA.validate_request(**{**values, **kwargs})
    assert failure.value.pre_execution and 'never-send' not in str(failure.value)






@pytest.mark.parametrize('payload', [
    [], [SPAN, SPAN], None, 'raw private output', [],
    {**SPAN, 'score': True}, {**SPAN, 'score': float('nan')}, {**SPAN, 'score': float('inf')},
    {**SPAN, 'score': -1}, {**SPAN, 'score': 1.01}, {**SPAN, 'score': '0.97'},
    {**SPAN, 'score': 10 ** 1000}, {**SPAN, 'answer': '\ud800'},
    {**SPAN, 'start': True}, {**SPAN, 'start': -1}, {**SPAN, 'end': len(CONTEXT) + 1},
    {**SPAN, 'start': 16}, {**SPAN, 'answer': ''}, {**SPAN, 'answer': 'Berkeley'},
    {**SPAN, 'end': 16.0}, {**SPAN, 'answer': {'private': 'raw'}},
])
def test_finite_bounded_exact_answer_span_required(payload):
    with pytest.raises(ProviderFailure) as failure:
        HFServerlessQA._answer_span(payload, CONTEXT)
    assert failure.value.code in {'MALFORMED_QA_RESPONSE', 'INVALID_QA_ANSWER_SPAN'}
    assert 'raw private' not in str(failure.value)


def test_unicode_span_indexes_bind_original_context():
    context = '名字是 Clara。'
    span = {'answer': 'Clara', 'score': .9, 'start': 4, 'end': 9}
    assert HFServerlessQA._answer_span(span, context)['answer'] == 'Clara'


@pytest.mark.parametrize('raw', [
    b'{"answer":"Clara","score":0.97,"start":11,"end":16,"end":30}',
    b'not-json private token=never-print', b'\xff', b'{"score":NaN}', b'{"score":1e999}',
])
def test_malformed_or_duplicate_json_is_rejected(raw):
    with pytest.raises(ProviderFailure, match='MALFORMED_QA_RESPONSE'):
        HFServerlessQA._decode(raw)










@pytest.mark.parametrize('kwargs', [
    {'secret_ref': 'env:OTHER_KEY'}, {'secret_ref': 'file:../token'},
    {'secret_ref': []},
    {'model': 'other/model'}, {'model': HFServerlessQA.MODEL + ':deepinfra'},
    {'secret_resolver': None},
])
def test_model_and_credential_scope_cannot_be_redirected(kwargs):
    with pytest.raises(ValueError):
        HFServerlessQA(**kwargs)


def test_both_qa_execution_boundaries_and_health_never_read_secret_or_transport():
    def forbidden(*args, **kwargs):
        pytest.fail('retired QA must not resolve credentials or enter transport')
    provider = HFServerlessQA(secret_resolver=forbidden, transport=forbidden)
    assert provider.health()['readiness'] == 'POLICY_BLOCKED'
    assert provider.health()['network_probe_performed'] is False
    for call in (provider.answer(context=CONTEXT, question=QUESTION, data_classification='CLOUD_PERMITTED'),
                 provider._answer_once(context=CONTEXT, question=QUESTION, timeout_seconds=15)):
        with pytest.raises(ProviderFailure, match='EXTERNAL_PROVIDER_EXECUTION_RETIRED') as error:
            asyncio.run(call)
        assert error.value.pre_execution
