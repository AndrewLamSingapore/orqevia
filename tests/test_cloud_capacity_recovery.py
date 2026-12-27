"""Historical capacity metadata cannot establish execution or grant admission."""
import pytest
from app.provider_runtime import capacity_rejection, _clean_rejected_admission

@pytest.mark.parametrize('value', [
    {'error': {'code': 'model_at_capacity'}},
    {'error': {'code': 'model_capacity_exceeded'}},
    {'error': {'message': 'Selected model is at capacity. Please try a different model.'}},
])
def test_capacity_metadata_is_explicit(value):
    assert capacity_rejection(value)
    assert _clean_rejected_admission(value, 503)

@pytest.mark.parametrize('value', [{}, None, {'error': {'code': 'service_unavailable'}},
    {'error': {'message': 'generic 503'}}])
def test_generic_failure_does_not_prove_rejected_capacity(value):
    assert not capacity_rejection(value)
