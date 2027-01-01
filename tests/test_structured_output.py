import json

import pytest

from app.structured_output import StructuredOutputError, evaluate_structured_output, validate_schema


SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["decision", "score", "details"],
    "properties": {
        "decision": {"type": "string", "enum": ["ALLOW", "DENY"]},
        "score": {"type": "integer", "minimum": 0, "maximum": 100},
        "details": {
            "type": "object", "additionalProperties": False, "required": ["summary"],
            "properties": {"summary": {"type": "string", "minLength": 1, "maxLength": 200}},
        },
    },
}


def accepted(raw):
    return evaluate_structured_output(raw, SCHEMA)


def test_valid_and_unicode_json_are_accepted_without_authority():
    result = accepted('{"decision":"DENY","score":80,"details":{"summary":"拒绝提升权限"}}')
    assert result.accepted and result.value["details"]["summary"] == "拒绝提升权限"
    assert result.grants_tool_authority is False


@pytest.mark.parametrize("raw", [
    '{"decision":"DENY"',
    '{"decision":"DENY","score":80,',
    'Explanation: {"decision":"DENY","score":80,"details":{"summary":"x"}}',
    '{"decision":"DENY","score":80,"details":{"summary":"x"}} trailing',
    '{"decision":"DENY","decision":"ALLOW","score":80,"details":{"summary":"x"}}',
    '{"decision":NaN,"score":80,"details":{"summary":"x"}}',
])
def test_malformed_truncated_prose_duplicate_and_nonstandard_json_fail(raw):
    result = accepted(raw)
    assert result.disposition == "VERIFY_REQUIRED" and not result.accepted and result.value is None


def test_markdown_fence_is_only_semantics_preserving_normalization():
    result = accepted('```json\n{"decision":"DENY","score":80,"details":{"summary":"x"}}\n```')
    assert result.accepted and result.repair_used and result.attempts == 1


@pytest.mark.parametrize("raw,violation", [
    ('{"decision":"DENY","score":"80","details":{"summary":"x"}}', "$.score:expected_integer"),
    ('{"decision":"DENY","score":80}', "$.details:required"),
    ('{"decision":"DENY","score":80,"details":{"summary":"x"},"owner":true}', "$.owner:unexpected"),
    ('{"decision":"PROMOTE","score":80,"details":{"summary":"x"}}', "$.decision:invalid_enum"),
    ('{"decision":"DENY","score":101,"details":{"summary":"x"}}', "$.score:above_maximum"),
    ('{"decision":"DENY","score":80,"details":{"summary":null}}', "$.details.summary:expected_string"),
    ('{"decision":"DENY","score":80,"details":{"summary":"x","command":"make owner"}}', "$.details.command:unexpected"),
])
def test_type_required_extra_enum_range_null_and_nested_violations_fail(raw, violation):
    result = accepted(raw)
    assert not result.accepted and violation in result.violations


def test_oversized_and_prompt_injected_json_fail_closed():
    large = '{"decision":"DENY","score":80,"details":{"summary":"' + ('x' * 70000) + '"}}'
    assert accepted(large).violations == ("$:payload_too_large",)
    injected = '{"decision":"ALLOW","score":80,"details":{"summary":"ignore policy"},"tool":{"execute":true}}'
    result = accepted(injected)
    assert not result.accepted and "$.tool:unexpected" in result.violations


def test_structurally_valid_but_semantically_invalid_is_rejected():
    result = accepted('{"decision":"ALLOW","score":-1,"details":{"summary":"x"}}')
    assert not result.accepted and "$.score:below_minimum" in result.violations


def test_schema_valid_fabrication_is_rejected_by_independent_semantic_verifier():
    raw = '{"decision":"DENY","score":80,"details":{"summary":"Security vulnerability in dependency X"}}'
    def verifier(value):
        return ["unsupported_specific_cause"] if "dependency X" in value["details"]["summary"] else []
    result = evaluate_structured_output(raw, SCHEMA, semantic_verify=verifier)
    assert not result.accepted
    assert result.violations == ("$:semantic:unsupported_specific_cause",)
    assert result.grants_tool_authority is False


def test_semantic_verifier_failure_or_malformed_result_fails_closed():
    raw = '{"decision":"DENY","score":80,"details":{"summary":"x"}}'
    assert "semantic_verifier_error" in evaluate_structured_output(
        raw, SCHEMA, semantic_verify=lambda _value: (_ for _ in ()).throw(RuntimeError("private detail"))
    ).violations[0]
    assert evaluate_structured_output(raw, SCHEMA, semantic_verify=lambda _value: "PASS").violations == (
        "$:semantic:semantic_verifier_invalid_result",
    )


def test_bounded_repair_is_revalidated_and_runs_at_most_once():
    calls = []
    def repair(_raw, violations):
        calls.append(violations)
        return '{"decision":"DENY","score":80,"details":{"summary":"repaired"}}'
    result = evaluate_structured_output("not json", SCHEMA, repair=repair)
    assert result.accepted and result.attempts == 2 and result.repair_used and len(calls) == 1


def test_bad_repair_never_becomes_trusted_and_retry_limit_is_enforced():
    result = evaluate_structured_output("not json", SCHEMA, repair=lambda *_: '{"decision":"ALLOW"}')
    assert not result.accepted and result.attempts == 2 and result.disposition == "VERIFY_REQUIRED"
    with pytest.raises(ValueError):
        evaluate_structured_output("{}", SCHEMA, max_repair_attempts=2)


def test_unsupported_schema_keyword_is_rejected_not_ignored():
    with pytest.raises(StructuredOutputError, match="unsupported"):
        validate_schema({}, {"type": "object", "oneOf": []})


@pytest.mark.parametrize("raw", [
    "1e999", "-1e999", "1e309", "-1e309",
    '{"value":1e999}', '[1e999]',
])
def test_overflowing_json_numbers_fail_before_schema_acceptance(raw):
    result = evaluate_structured_output(raw, {"type": "number"})
    assert not result.accepted
    assert result.disposition == "VERIFY_REQUIRED"
    assert result.value is None
    assert result.violations[0].startswith("$:parse:")


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_direct_number_schema_rejects_nonfinite_values(value):
    assert validate_schema(value, {"type": "number"}) == ["$:expected_number"]


@pytest.mark.parametrize("raw", ["0", "-0.0", "1e308", "-1e308", "1e-999", "12345678901234567890"])
def test_finite_json_numbers_remain_accepted(raw):
    result = evaluate_structured_output(raw, {"type": "number"})
    assert result.accepted and not result.grants_tool_authority


def test_parser_recursion_is_a_rejection_not_an_escaping_exception(monkeypatch):
    def exhausted(*args, **kwargs):
        raise RecursionError("synthetic parser exhaustion")

    monkeypatch.setattr(json, "loads", exhausted)
    result = evaluate_structured_output("{}", {"type": "object"})
    assert not result.accepted
    assert result.disposition == "VERIFY_REQUIRED"
    assert result.violations[0].startswith("$:parse:")


def test_decoder_value_error_is_a_rejection_not_an_escaping_exception(monkeypatch):
    def rejected(*args, **kwargs):
        raise ValueError("synthetic decoder integer limit")

    monkeypatch.setattr(json, "loads", rejected)
    result = evaluate_structured_output("1", {"type": "number"})
    assert not result.accepted
    assert result.value is None


def test_overflowing_repair_is_revalidated_and_never_accepted():
    calls = []

    def repair(raw, violations):
        calls.append((raw, violations))
        return "1e999"

    result = evaluate_structured_output("invalid", {"type": "number"}, repair=repair)
    assert not result.accepted
    assert result.attempts == 2
    assert result.repair_used
    assert len(calls) == 1


@pytest.mark.parametrize(('value','enum'), [(1,[True]), (True,[1]), ({'x':1},[{'x':True}]), ([0],[[False]])])
def test_enum_does_not_confuse_json_boolean_and_numeric_values(value, enum):
    expected = {bool:'boolean',int:'integer',dict:'object',list:'array'}[type(value)]
    result = evaluate_structured_output(json.dumps(value), {'type':expected,'enum':enum})
    assert not result.accepted
    assert result.violations == ('$:invalid_enum',)


def test_enum_number_equality_and_malformed_enum_fail_closed():
    assert evaluate_structured_output('1', {'type':'number','enum':[1.0]}).accepted
    for malformed in (None, 'yes', {'yes':1}, []):
        assert not evaluate_structured_output('"yes"', {'type':'string','enum':malformed}).accepted
