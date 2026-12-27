"""Rejected admission must not hide output, usage or duplicate JSON keys."""
import pytest
from app.provider_runtime import _decode_wire_json, _clean_rejected_admission, capacity_rejection

AMBIGUOUS = [
    b'{"error":{"code":"model_at_capacity"},"usage":{"prompt_tokens":1,"completion_tokens":1}}',
    b'{"error":{"code":"model_at_capacity"},"choices":[{"message":{"content":"already completed"}}]}',
    b'{"error":{"code":"model_at_capacity"},"result":"already completed"}',
    b'{"error":{"code":"model_at_capacity","usage":{"completion_tokens":1}}}',
    b'{"error":{"code":"model_at_capacity","details":{"output":"already completed"}}}',
    b'{"error":{"code":"unknown"},"error":{"code":"model_at_capacity"}}',
    b'{"error":{"code":"unknown","code":"model_at_capacity"}}',
    b'{"error":{"co\\u0064e":"unknown","code":"model_at_capacity"}}',
    b'{"error":{"code":"model_at_capacity","message":{"private":"raw-upstream"}}}',
    b'{"error":{"code":[],"message":"Selected model is at capacity. Please try a different model."}}',
    b'{"error":{"code":"model_at_capacity"},"metadata":NaN}',
    b'{"error":{"code":"model_at_capacity"},"metadata":1e999}',
    b'[{"error":{"code":"model_at_capacity"}}]',
    b'private raw-upstream non-JSON response',
    b'{"error":{"code":"model_at_capacity"},"content":"already completed"}',
    b'{"error":{"code":"model_at_capacity"},"delta":{"content":"already completed"}}',
    b'{"error":{"code":"model_at_capacity"},"total_tokens":3}',
    b'{"error":{"code":"model_at_capacity"},"tokens":["already completed"]}',
    b'{"error":{"code":"model_at_capacity","details":{"content":"already completed"}}}',
    b'{"error":{"code":"model_at_capacity","details":{"total_tokens":3}}}',
    b'{"error":{"code":"model_at_capacity"},"unrecognized_payload":{"answer":"already completed"}}',
    b'{"error":{"code":"model_at_capacity","unrecognized":"already completed"}}',
    b'{"error":{"code":"model_at_capacity"},"status":200}',
    b'{"error":{"code":"model_at_capacity"},"retry_after":-1}',
]


@pytest.mark.parametrize('status', [503, 429])
@pytest.mark.parametrize('raw', AMBIGUOUS, ids=[
    'usage', 'choices', 'result', 'nested-usage', 'nested-output', 'duplicate-error',
    'duplicate-code', 'duplicate-decoded-code', 'malformed-message', 'malformed-code', 'nonfinite-json', 'overflow-number',
    'nonobject-json', 'invalid-json', 'content', 'delta',
    'total-tokens', 'tokens', 'nested-content', 'nested-total-tokens',
    'unsupported-root-envelope', 'unsupported-error-envelope', 'contradictory-status', 'invalid-retry-metadata'])
def test_ambiguous_error_never_dispatches_alternate_or_invents_usage(status, raw):
    try:
        value = _decode_wire_json(raw)
    except (ValueError, UnicodeError):
        return
    assert not _clean_rejected_admission(value, status)


@pytest.mark.parametrize('status,raw,code', [
    (503, b'{"error":{"code":"model_at_capacity"}}', 'CAPACITY'),
    (503, b'{"error":{"message":"Selected model is at capacity. Please try a different model."}}', 'CAPACITY'),
    (429, b'{"error":{"code":"rate_limit_exceeded","message":"Rate limited"}}', 'RATE_LIMIT'),
    (503, b'{"error":{"code":"model_at_capacity","message":"At capacity","type":"server_error","param":null},"status":503,"request_id":"fixture-request","retry_after":1}', 'CAPACITY'),
    (429, b'{"error":{"code":"rate_limit_exceeded","message":"Rate limited","type":"rate_limit_error","param":null},"status_code":429,"requestId":"fixture-request","retry_after_seconds":1}', 'RATE_LIMIT'),
])
def test_clean_rejected_admission_metadata(status, raw, code):
    value = _decode_wire_json(raw)
    assert _clean_rejected_admission(value, status)
    assert capacity_rejection(value) is (code == 'CAPACITY')


@pytest.mark.parametrize('event', [
    '{"choices":[{"delta":{"content":"hidden"}}],"choices":[]}',
    '{"usage":{"prompt_tokens":100,"prompt_tokens":1,"completion_tokens":1}}',
    '{"cho\\u0069ces":[{"delta":{"content":"hidden"}}],"choices":[]}',
    '{"error":{"code":"unknown","code":"model_at_capacity"}}',
])
def test_duplicate_sse_keys_fail_closed_without_safe_replay(event):
    with pytest.raises(ValueError):
        _decode_wire_json(event)


def test_empty_503_stays_ambiguous():
    with pytest.raises(ValueError):
        _decode_wire_json(b'')
    assert not capacity_rejection({})
