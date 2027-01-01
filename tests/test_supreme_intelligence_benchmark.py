import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("benchmark_local_models", ROOT / "scripts" / "benchmark_local_models.py")
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def test_builtin_tasks_cover_required_supreme_dimensions_without_storing_answers():
    tasks = MODULE.validate_tasks(MODULE.DEFAULT_TASKS)
    assert {task["category"] for task in tasks} == {
        "reasoning", "coding", "structured_output", "chinese", "english", "tool_selection", "retrieval", "verification"
    }
    source = (ROOT / "scripts" / "benchmark_local_models.py").read_text(encoding="utf-8")
    assert '"response": answer' not in source


@pytest.mark.parametrize(
    ("category", "answer", "passed"),
    [
        ("structured_output", '{"decision":"BLOCKED","reason":"one check failed"}', True),
        ("structured_output", "not json", False),
        ("chinese", "我是 ORQEVIA，很高兴为你服务。", True),
        ("chinese", "I am ORQEVIA.", False),
        ("verification", "The claim is incorrect; the correct product is 102.", True),
    ],
)
def test_scoring_is_deterministic_and_language_aware(category, answer, passed):
    task = next(item for item in MODULE.DEFAULT_TASKS if item["category"] == category)
    result, failures = MODULE.score_answer(task, answer)
    assert result is passed
    assert bool(failures) is (not passed)


def test_task_validation_fails_closed_on_malformed_input():
    with pytest.raises(SystemExit):
        MODULE.validate_tasks([])
    with pytest.raises(SystemExit):
        MODULE.validate_tasks([{"category": "reasoning"}])
    with pytest.raises(SystemExit):
        MODULE.validate_tasks([{"category": "reasoning", "prompt": "vacuous"}])


def test_report_contract_names_truthful_resource_scope():
    source = (ROOT / "scripts" / "benchmark_local_models.py").read_text(encoding="utf-8")
    for value in ("host_cpu", "host_ram", "not measured by this container-local harness", "ollama_api_timing"):
        assert value in source
    assert "tokens_per_second" in source
    assert "error_type" in source
    assert '"error": str(error)' not in source


def test_active_benchmark_uses_current_product_identity():
    tasks = MODULE.validate_tasks(MODULE.DEFAULT_TASKS)
    for task in tasks:
        assert 'JARVIS' not in task['prompt']
        assert 'PRIME' not in task['prompt']
    identity_tasks = [task for task in tasks if task['category'] in {'chinese', 'english'}]
    assert len(identity_tasks) == 2
    for task in identity_tasks:
        assert 'ORQEVIA' in task['prompt']
        assert 'orqevia' in task['must_include']
        assert MODULE.score_answer(task, 'I am JARVIS. ?? JARVIS?')[0] is False


@pytest.mark.parametrize(
    "url",
    [
        "https://example.invalid:11434",
        "http://localhost:11434",
        "http://127.0.0.1:8080",
        "http://user@127.0.0.1:11434",
        "http://127.0.0.1:11434/path",
        "http://127.0.0.1:11434/?redirect=external",
    ],
)
def test_benchmark_rejects_noncanonical_local_endpoints(url):
    with pytest.raises(ValueError):
        MODULE.validate_base_url(url)


def test_benchmark_accepts_literal_loopback():
    assert MODULE.validate_base_url("http://127.0.0.1:11434/") == "http://127.0.0.1:11434"
    assert MODULE.validate_base_url("http://[::1]:11434") == "http://[::1]:11434"


def test_redirect_is_rejected_without_new_request():
    import urllib.error
    import urllib.request

    with pytest.raises(urllib.error.HTTPError):
        MODULE.NoRedirect().redirect_request(
            urllib.request.Request("http://127.0.0.1:11434/api/tags"),
            None, 302, "redirect", {}, "https://example.invalid",
        )


def test_structured_scoring_rejects_ambiguous_numeric_and_missing_null():
    task = {"must_be_json": True, "json_equals": {"score": 1}}
    assert MODULE.score_answer(task, '{"score":1}')[0]
    assert MODULE.score_answer(task, '{"score":1.0}')[0]
    for answer in (
        '{"score":true}', '{"score":0,"score":1}', '{"score":1,"extra":NaN}',
        '{"score":1,"extra":1e400}', '{"score":1,"nested":{"a":1,"a":2}}',
        '```json\n{"score":1}\n```', None, {"score": 1}, "",
    ):
        assert not MODULE.score_answer(task, answer)[0]
    nullable = {"must_be_json": True, "json_equals": {"score": None}}
    assert MODULE.score_answer(nullable, '{"score":null}')[0]
    assert not MODULE.score_answer(nullable, '{}')[0]
    nested = {"must_be_json": True, "json_equals": {"nested": [1, {"ok": True}]}}
    assert not MODULE.score_answer(nested, '{"nested":[true,{"ok":1}]}')[0]


@pytest.mark.parametrize("bad", [
    {"must_include": "anything"}, {"must_include": [""]},
    {"must_exclude": [True]}, {"must_be_json": "false"},
    {"must_contain_cjk": 1}, {"json_equals": [1]},
    {"required_json_keys": ["a"]}, {"json_equals": {"a": 1}},
])
def test_malformed_assertions_rejected_before_model_request(bad):
    with pytest.raises(SystemExit):
        MODULE.validate_tasks([{"category": "test", "prompt": "fixture", **bad}])


def test_mock_report_preserves_unknown_measurements_and_does_not_echo_assertions():
    import contextlib
    import io
    import sys
    import tempfile
    from unittest.mock import patch

    secret_marker = "synthetic-private-assertion-32"
    tasks = [
        {"category": "fixture", "prompt": "synthetic prompt", "must_include": [secret_marker]},
        {"category": "fixture", "prompt": "synthetic prompt", "must_include": ["ok"]},
        {"category": "fixture", "prompt": "synthetic prompt", "must_include": ["ok"]},
        {"category": "fixture", "prompt": "synthetic prompt", "must_include": ["ok"]},
    ]
    responses = [
        {"response": "no", "done": True},
        {"response": "ok", "done": True, "prompt_eval_count": True,
         "eval_count": 3.9, "eval_duration": "1000000000"},
        {"response": "ok", "done": True, "prompt_eval_count": 0,
         "eval_count": 0, "eval_duration": 1_000_000_000},
        {"response": {"ok": True}, "done": True, "eval_count": 2**63},
    ]
    with tempfile.TemporaryDirectory() as directory:
        task_path = Path(directory) / "tasks.json"
        task_path.write_text(json.dumps(tasks), encoding="utf-8")
        output = io.StringIO()
        with patch.object(sys, "argv", ["benchmark", "--tasks", str(task_path), "--models", "fixture:1b"]), \
             patch.object(MODULE, "request_json", side_effect=[
                 {"models": [{"name": "fixture:1b", "digest": "synthetic"}]}, *responses
             ]) as transport, contextlib.redirect_stdout(output):
            assert MODULE.main() == 0
    raw = output.getvalue()
    assert secret_marker not in raw and "synthetic prompt" not in raw
    report = json.loads(raw)
    assert report["schema_version"] == "2.1"
    assert report["offline_resilience"].startswith("not verified")
    model = report["models"][0]
    assert model["pass_rate"] == 0.5
    assert model["median_successful_tokens_per_second"] == 0.0
    first, malformed, zero, nontext = model["tasks"]
    assert not first["passed"] and first["prompt_tokens"] is None
    assert malformed["passed"]
    assert all(malformed[key] is None for key in ("prompt_tokens", "generated_tokens", "tokens_per_second"))
    assert zero["passed"] and zero["generated_tokens"] == 0 and zero["tokens_per_second"] == 0
    assert not nontext["passed"] and nontext["response_chars"] == 0
    assert transport.call_count == 5


def test_response_json_decoder_rejects_duplicate_wire_keys_and_nonfinite_values():
    from unittest.mock import MagicMock, patch

    for raw in (b'{"done":true,"done":false}', b'{"eval_count":NaN}', b'{"eval_duration":1e400}'):
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value.read.return_value = raw
        with patch.object(MODULE.urllib.request, "build_opener", return_value=opener):
            try:
                MODULE.request_json("http://127.0.0.1:11434/api/tags")
            except ValueError:
                pass
            else:
                raise AssertionError("malformed wire JSON accepted")


def test_invalid_model_selection_fails_before_any_generation():
    import sys
    from unittest.mock import patch

    for invalid in ("remote:cloud", "fixture-embed", "missing"):
        with patch.object(sys, "argv", ["benchmark", "--models", "fixture:1b", invalid]), \
             patch.object(MODULE, "request_json", return_value={
                 "models": [{"name": "fixture:1b"}, {"name": "remote:cloud"},
                            {"name": "fixture-embed"}, {"name": 1}]
             }) as transport:
            try:
                MODULE.main()
            except SystemExit as error:
                assert "installed local generation models" in str(error)
            else:
                raise AssertionError("invalid model selection accepted")
            assert transport.call_count == 1
