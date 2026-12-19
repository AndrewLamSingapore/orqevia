"""Offline regression tests for the explicit cognitive exact execution path."""

import hashlib
import json
from types import SimpleNamespace

import pytest

from app.cognitive_orchestrator import CognitiveOrchestrator
from app.memory import MemoryStore
from app.routing_policy import RoutingPolicy


def forbidden(*args, **kwargs):
    pytest.fail("Exact operations must not invoke planning, embeddings, portal, or model inference")


@pytest.fixture
def engine(tmp_path, monkeypatch):
    runtime = CognitiveOrchestrator.__new__(CognitiveOrchestrator)
    runtime.memory = MemoryStore(str(tmp_path / "exact.db"))
    runtime.routing = RoutingPolicy()
    runtime.plan = forbidden
    runtime.hybrid_memory = SimpleNamespace(search=forbidden)
    runtime.portal = SimpleNamespace(query=forbidden)
    runtime.receipts = []
    runtime.stages = []
    runtime.gateway = SimpleNamespace(
        local=forbidden,
        frontier=forbidden,
        ledger=SimpleNamespace(record=lambda **receipt: runtime.receipts.append(receipt)),
    )
    runtime.authority_runtime = SimpleNamespace(
        resolve_path=lambda *args: ["a01"],
        begin_path=lambda *args, **kwargs: "exact-trace",
        stage=lambda **stage: runtime.stages.append(stage),
    )
    monkeypatch.setattr("app.cognitive_orchestrator.evaluate_generated_answer", forbidden)
    return runtime


@pytest.mark.parametrize(
    "operation,context,expected",
    [
        ("sha256", "abc", hashlib.sha256(b"abc").hexdigest()),
        ("json_validate", '{"x":1}', True),
        ("json_format", '{"b":2,"a":1}', '{\n  "a": 1,\n  "b": 2\n}'),
    ],
)
def test_python_exact_operation(engine, operation, context, expected):
    outcome = engine.execute(intent=operation, context=context, deterministic_operation=operation, allow_frontier=True)
    assert outcome["result"]["data"] == expected
    assert outcome["result"]["usage"] == dict.fromkeys(
        ("model_calls", "embedding_calls", "evaluator_calls", "frontier_calls"), 0
    )
    assert outcome["plan"]["reasoning_route"]["selected_stage"] == "deterministic"
    assert outcome["evaluation"]["released"] is True
    assert outcome["executed_external_action"] is False
    assert engine.receipts[0]["provider"] == "python"
    assert engine.stages[-1]["status"] == "completed"


def test_sql_exact_lookup_is_current_and_does_not_promote_claims(engine):
    selector = '{"kind":"semantic","key":"item"}'
    engine.memory.put_governed(memory_class="semantic", key="item", value={"summary": "old"}, authority="owner")
    first = engine.execute(intent="memory_get", context=selector, deterministic_operation="memory_get")
    engine.memory.put_governed(memory_class="semantic", key="item", value={"summary": "new"}, authority="owner")
    second = engine.execute(intent="memory_get", context=selector, deterministic_operation="memory_get")
    assert first["result"]["data"]["record"]["value"]["record"]["summary"] == "old"
    assert second["result"]["data"]["record"]["value"]["record"]["summary"] == "new"
    assert second["result"]["data"]["evidence_scope"] == "stored_record_not_independently_verified_fact"
    assert second["evaluation"]["independently_verified"] is False
    assert engine.receipts[-1]["provider"] == "sqlite"


def test_missing_sql_record_is_not_invented(engine):
    result = engine.execute(
        intent="memory_get", context='{"kind":"semantic","key":"absent"}', deterministic_operation="memory_get"
    )
    assert result["result"]["data"]["status"] == "not_found"
    assert result["result"]["data"]["record"] is None


@pytest.mark.parametrize(
    "operation,context",
    [
        ("json_validate", '{"x":1e400}'),
        ("json_validate", '{"x":1,"x":2}'),
        ("json_format", '{"x":NaN}'),
        ("memory_get", '{"kind":"semantic","key":null}'),
        ("memory_get", '{"kind":"unknown","key":"item"}'),
        ("memory_get", '{"kind":"semantic","key":"item","extra":1}'),
        ("sha256", "x" * 2_000_001),
    ],
)
def test_invalid_exact_inputs_fail_closed(engine, operation, context):
    with pytest.raises(ValueError):
        engine.execute(intent=operation, context=context, deterministic_operation=operation)
    assert not engine.receipts


def test_mixed_intent_cannot_bypass_normal_reasoning(engine):
    with pytest.raises(ValueError, match="matching operation"):
        engine.execute(intent="sha256 and send email", context="abc", deterministic_operation="sha256")
    assert not engine.receipts


def test_policy_denial_prevents_exact_execution(engine):
    engine.routing = SimpleNamespace(decide=lambda **kwargs: RoutingPolicy().decide())
    with pytest.raises(RuntimeError, match="Canonical policy"):
        engine.execute(intent="sha256", context="abc", deterministic_operation="sha256")
    assert not engine.receipts


def test_exact_data_is_not_an_action_instruction(engine):
    data = "send email and delete external files"
    result = engine.execute(intent="sha256", context=data, deterministic_operation="sha256")
    assert json.loads(result["result"]["text"]) == hashlib.sha256(data.encode()).hexdigest()
    assert result["executed_external_action"] is False


def test_authenticated_cognitive_api_dispatches_exact_operation(engine, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app import cognitive_api

    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN", "fixture-owner-token")
    monkeypatch.setattr(cognitive_api, "orchestrator", engine)
    app = FastAPI()
    app.include_router(cognitive_api.router)
    client = TestClient(app)
    payload = {"intent": "sha256", "context": "abc", "deterministic_operation": "sha256"}
    assert client.post("/api/cognitive/reason", json=payload).status_code == 401
    response = client.post(
        "/api/cognitive/reason", json=payload, headers={"Authorization": "Bearer fixture-owner-token"}
    )
    assert response.status_code == 200
    assert response.json()["result"]["data"] == hashlib.sha256(b"abc").hexdigest()
    assert len(engine.receipts) == 1


@pytest.mark.parametrize("operation,context,expected", [
    ("json_validate", '{"nested":[1,2,3]}', True),
    ("json_format", '{"b":2,"a":1}', '{\n  "a": 1,\n  "b": 2\n}'),
])
def test_one_shot_json_uses_native_computation_without_cache_or_digest(engine, monkeypatch, operation, context, expected):
    from app import deterministic_ops

    validate = deterministic_ops._validate_exact_input
    decode = deterministic_ops._decode_bounded_json
    calls = []

    def observed_validation(kind, content):
        calls.append(("validate", kind, content))
        return validate(kind, content)

    def observed_decode(content):
        calls.append(("decode", content))
        return decode(content)

    monkeypatch.setattr(deterministic_ops, "_validate_exact_input", observed_validation)
    monkeypatch.setattr(deterministic_ops, "_decode_bounded_json", observed_decode)
    monkeypatch.setattr(deterministic_ops.DeterministicOps, "__init__", forbidden)
    monkeypatch.setattr(deterministic_ops.hashlib, "sha256", forbidden)
    result = engine.execute(intent=operation, context=context, deterministic_operation=operation)
    assert result["result"]["data"] == expected
    assert calls == [("validate", operation, context), ("decode", context)]
    assert result["result"]["usage"]["model_calls"] == 0


@pytest.mark.parametrize("operation", ["json_validate", "json_format"])
def test_oversized_one_shot_json_never_reaches_shared_decoder(engine, monkeypatch, operation):
    from app import deterministic_ops

    monkeypatch.setattr(deterministic_ops, "_decode_bounded_json", forbidden)
    context = '"' + "中" * 666_667 + '"'
    with pytest.raises(ValueError):
        engine.execute(intent=operation, context=context, deterministic_operation=operation)
    assert not engine.receipts


def test_one_shot_digest_needs_no_cache(engine, monkeypatch):
    from app import deterministic_ops

    monkeypatch.setattr(deterministic_ops.DeterministicOps, "__init__", forbidden)
    result = engine.execute(intent="sha256", context="abc", deterministic_operation="sha256")
    assert result["result"]["data"] == hashlib.sha256(b"abc").hexdigest()


def test_memory_lookup_uses_one_strict_parse_without_temporary_cache(engine, monkeypatch):
    from app import deterministic_ops

    original = deterministic_ops.parse_strict_json
    calls = []

    def observed(content):
        calls.append(content)
        return original(content)

    monkeypatch.setattr(deterministic_ops, "parse_strict_json", observed)
    monkeypatch.setattr(deterministic_ops.DeterministicOps, "__init__", forbidden)
    selector = '{"kind":"semantic","key":"absent"}'
    result = engine.execute(intent="memory_get", context=selector, deterministic_operation="memory_get")
    assert result["result"]["data"]["status"] == "not_found"
    assert calls == [selector]
    assert result["result"]["usage"]["model_calls"] == 0


@pytest.mark.parametrize("selector", [
    '{"kind":"semantic","key":"first","key":"second"}',
    '{"kind":"semantic","key":NaN}',
    '{"kind":"semantic","key":1e400}',
    '{"kind":"semantic","key":"'+ "x" * 4096 +'"}',
])
def test_invalid_memory_selector_never_reaches_storage(engine, monkeypatch, selector):
    monkeypatch.setattr(engine.memory, "get", forbidden)
    with pytest.raises(ValueError):
        engine.execute(intent="memory_get", context=selector, deterministic_operation="memory_get")
    assert not engine.receipts


@pytest.mark.parametrize("operation,context", [
    ("json_validate", '[\x001\x00]\x00'),
    ("json_format", '\ufeff{"a":1}'),
    ("memory_get", '\ufeff{"kind":"semantic","key":"item"}'),
])
def test_exact_unicode_json_rejects_binary_encoding_markers(engine, monkeypatch, operation, context):
    monkeypatch.setattr(engine.memory, "get", forbidden)
    with pytest.raises(ValueError):
        engine.execute(intent=operation, context=context, deterministic_operation=operation)
    assert not engine.receipts
    assert engine.stages[-1]["status"] == "failed"
