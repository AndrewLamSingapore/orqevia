"""Actual operation, journal and scope tests; not live production evidence."""

import hashlib
import json
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import fabric_runtime as runtime
from app.collective_api import router
from app.collective_intelligence import CollectivePrincipal

OWNER = "runtime-test-owner"
TOKEN = "runtime-test-authority-token-20261024"


def principal(tenant="test", owner="owner-a"):
    return CollectivePrincipal(tenant, owner, "test-actor", roles=frozenset({"OWNER"}))


def run(tmp_path, fabric="f04", operation="distance_km", parameters=None, *, identity=None, execution_id=None):
    return runtime.execute_fabric(
        fabric,
        operation,
        parameters if parameters is not None else {"a": [0, 0], "b": [0, 1]},
        principal=identity or principal(),
        data_root=tmp_path,
        execution_id=execution_id or str(uuid.uuid4()),
    )


def test_real_distance_and_hash_readback(tmp_path):
    receipt = run(tmp_path)
    assert receipt["status"] == "COMPLETED"
    assert receipt["result"]["distance_km"] == pytest.approx(111.195, abs=0.001)
    assert runtime.read_execution(tmp_path, receipt["execution_id"], principal()) == receipt
    assert (
        receipt["result_sha256"]
        == hashlib.sha256(json.dumps(receipt["result"], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    )
    checked = run(tmp_path, "f12", "verify_execution_integrity", {"execution_id": receipt["execution_id"]})["result"]
    assert checked["integrity_verified"] is True and checked["correctness_verified"] is False


@pytest.mark.parametrize(
    "parameters",
    [
        {"a": [0, 0], "b": [91, 0]},
        {"a": [0, 0], "b": [0, 1], "role": "SYSTEM"},
        {"a": [0, True], "b": [0, 1]},
        {"a": [0, float("nan")], "b": [0, 1]},
    ],
)
def test_invalid_inputs_cannot_pass(tmp_path, parameters):
    with pytest.raises(ValueError):
        run(tmp_path, parameters=parameters)


def test_unknown_operation_and_fabric_do_not_execute(tmp_path):
    with pytest.raises(ValueError):
        run(tmp_path, operation="shell")
    with pytest.raises(runtime.FabricUnavailable):
        run(tmp_path, fabric="f37")


def test_extremely_large_integer_is_validation_error_not_overflow():
    with pytest.raises(ValueError):
        runtime._validate(10**1000, {"type": "number", "minimum": -1e12, "maximum": 1e12})


def test_replay_is_once_and_cannot_rebind(tmp_path):
    identifier = str(uuid.uuid4())
    first = run(tmp_path, execution_id=identifier)
    assert run(tmp_path, execution_id=identifier) == first
    with pytest.raises(runtime.FabricConflict):
        run(tmp_path, execution_id=identifier, parameters={"a": [1, 0], "b": [1, 1]})
    with pytest.raises(runtime.FabricConflict):
        run(tmp_path, execution_id=identifier, identity=principal(owner="other"))
    with pytest.raises(KeyError):
        runtime.read_execution(tmp_path, identifier, principal(tenant="other"))


def test_concurrent_replay_never_duplicates_work(tmp_path):
    identifier = str(uuid.uuid4())
    with ThreadPoolExecutor(max_workers=4) as pool:
        records = list(pool.map(lambda _: run(tmp_path, execution_id=identifier), range(8)))
    assert all(record["execution_id"] == identifier for record in records)
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        assert db.execute("SELECT COUNT(*) FROM executions").fetchone()[0] == 1


def test_integrity_tamper_is_rejected(tmp_path):
    record = run(tmp_path)
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        db.execute("UPDATE executions SET result_json='{}' WHERE execution_id=?", (record["execution_id"],))
    with pytest.raises(runtime.FabricUnavailable, match="integrity"):
        runtime.read_execution(tmp_path, record["execution_id"], principal())


def test_owner_and_tenant_memory_namespaces(tmp_path):
    run(
        tmp_path,
        "f14",
        "store_context",
        {"key": "canary", "value": {"note": "cobaltcanary"}, "source": "test document"},
    )
    same = run(tmp_path, "f14", "search_context", {"query": "cobaltcanary"})["result"]["records"]
    assert len(same) == 1 and same[0]["source_authority"] == "MODEL"
    for identity in (principal(owner="other"), principal(tenant="other")):
        assert (
            run(tmp_path, "f14", "search_context", {"query": "cobaltcanary"}, identity=identity)["result"]["records"]
            == []
        )


def test_interruption_and_restart_never_mark_completion(tmp_path):
    class Interrupted(BaseException):
        pass

    identifier = str(uuid.uuid4())
    with patch.object(runtime, "_builtin", side_effect=Interrupted):
        with pytest.raises(Interrupted):
            run(tmp_path, execution_id=identifier)
    assert runtime.read_execution(tmp_path, identifier, principal())["status"] == "FAILED"
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        db.execute("UPDATE executions SET status='RUNNING' WHERE execution_id=?", (identifier,))
    assert runtime.recover_interrupted(tmp_path) == 1
    assert runtime.read_execution(tmp_path, identifier, principal())["status"] == "INTERRUPTED"


def test_tool_allowlist_arguments_and_governance(tmp_path):
    result = run(tmp_path, "f09", "invoke_tool", {"tool": "geo.distance", "arguments": {"a": [0, 0], "b": [0, 1]}})[
        "result"
    ]
    assert result["result"]["distance_km"] > 111 and result["credential_disclosed"] is False
    for tool in ("shell", "../secret", "mcp.unapproved"):
        with pytest.raises(ValueError):
            run(tmp_path, "f09", "invoke_tool", {"tool": tool, "arguments": {}})
    denied = run(tmp_path, "f24", "evaluate_tool_permission", {"tool": "geo.distance", "consequential": True})["result"]
    assert denied["allowed"] is False


@pytest.mark.parametrize(
    ("tool", "arguments", "valid"),
    [
        ("geo.distance", {}, {"a": [0, 0], "b": [0, 1]}),
        ("geo.distance", {"a": [91, 0], "b": [0, 1]}, {"a": [0, 0], "b": [0, 1]}),
        ("geo.distance", {"a": [0, 0], "b": [0, 1], "shell": "ignored"}, {"a": [0, 0], "b": [0, 1]}),
        ("mlp.reference", {"rows": []}, {"rows": [{"x": 0.5}]}),
        ("mlp.reference", {"rows": [{"x": True}]}, {"rows": [{"x": 0.5}]}),
        ("text.sha256", {}, {"text": "abc"}),
        ("text.sha256", {"text": True}, {"text": "abc"}),
        ("text.sha256", {"text": "\ud800"}, {"text": "abc"}),
        ("text.sha256", {"text": "x" * 8001}, {"text": "abc"}),
        ("text.sha256", {"text": "abc", "path": "/etc/passwd"}, {"text": "abc"}),
        ("json.validate", {}, {"text": "{}"}),
        ("json.validate", {"text": True}, {"text": "{}"}),
        ("json.validate", {"text": "\ud800"}, {"text": "{}"}),
        ("json.validate", {"text": "x" * 8001}, {"text": "{}"}),
        ("json.validate", {"text": "{}", "path": "/etc/passwd"}, {"text": "{}"}),
    ],
)
def test_invalid_nested_tool_input_does_not_bind_execution(tmp_path, tool, arguments, valid):
    identifier = str(uuid.uuid4())
    with patch.object(runtime, "_builtin") as dispatch:
        with pytest.raises(ValueError):
            run(tmp_path, "f09", "invoke_tool", {"tool": tool, "arguments": arguments}, execution_id=identifier)
        dispatch.assert_not_called()
    assert not (tmp_path / "fabric-runtime/executions.db").exists()
    receipt = run(tmp_path, "f09", "invoke_tool", {"tool": tool, "arguments": valid}, execution_id=identifier)
    assert receipt["status"] == "COMPLETED"
    assert receipt["result"]["tool"] == tool
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        assert db.execute("SELECT COUNT(*) FROM executions").fetchone()[0] == 1


def test_positional_coordinate_bounds_precede_journal_admission(tmp_path):
    with pytest.raises(ValueError):
        run(tmp_path, parameters={"a": [91, 0], "b": [0, 1]})
    assert not (tmp_path / "fabric-runtime/executions.db").exists()
    assert run(tmp_path, parameters={"a": [90, 180], "b": [-90, -180]})["status"] == "COMPLETED"


def test_local_tool_contract_and_governance_agree(tmp_path):
    contracts = runtime.executable_contracts()
    invoke = contracts["f09"]["operations"][0]
    expected = {"geo.distance": ("f04", "distance_km"), "mlp.reference": ("f06", "reference_infer"),
                "text.sha256": ("f09", "sha256_text"),
                "json.validate": ("f09", "validate_json")}
    assert invoke["input_schema"]["properties"]["tool"]["enum"] == list(expected)
    inputs = {variant["properties"]["tool"]["const"]: variant for variant in invoke["input_schema"]["oneOf"]}
    outputs = {variant["properties"]["tool"]["const"]: variant for variant in invoke["output_schema"]["oneOf"]}
    assert inputs.keys() == outputs.keys() == expected.keys()
    for tool, (fabric, operation) in expected.items():
        if tool in {"text.sha256", "json.validate"}:
            assert inputs[tool]["properties"]["arguments"] == {"type": "object", "additionalProperties": False,
                "required": ["text"], "properties": {"text": {"type": "string", "maxLength": 8000}}}
            if tool == "text.sha256":
                assert outputs[tool]["properties"]["result"]["properties"]["sha256"]["pattern"] == "^[a-f0-9]{64}$"
            else:
                assert outputs[tool]["properties"]["result"]["properties"] == {"valid": {"type": "boolean"}}
        else:
            target = next(op for op in contracts[fabric]["operations"] if op["operation"] == operation)
            assert inputs[tool]["properties"]["arguments"] == target["input_schema"]
            assert outputs[tool]["properties"]["result"] == target["output_schema"]
    for tool in (*expected, "shell", "mcp.unapproved"):
        for consequential in (False, True):
            decision = run(
                tmp_path, "f24", "evaluate_tool_permission", {"tool": tool, "consequential": consequential}
            )["result"]
            assert decision["allowed"] is (tool in expected and not consequential)
            assert decision["grants_consequential_authority"] is False


def test_actual_deployed_code_and_node_measurements(tmp_path):
    code = run(tmp_path, "f10", "inspect_deployed_module", {"module": "fabric_runtime"})["result"]
    assert "execute_fabric" in code["functions"] and code["bytes"] > 100
    node = run(tmp_path, "f33", "edge_telemetry", {})["result"]
    assert node["resident_bytes"] > 0 and node["physical_actions_enabled"] is False
    with pytest.raises(ValueError):
        run(tmp_path, "f10", "inspect_deployed_module", {"module": "../../secrets"})


def test_all_thirty_six_have_executable_scoped_contracts():
    contracts = runtime.executable_contracts()
    assert set(contracts) == {f"f{number:02d}" for number in range(1, 37)}
    assert all(contract["operations"] and contract["limitations"] for contract in contracts.values())


def test_multimodal_contract_has_single_authoritative_schema():
    from app.fabric_multimodal import CONTRACTS

    assembled = runtime.executable_contracts()
    assert assembled["f32"] == CONTRACTS["f32"]
    assembled["f32"]["operations"].clear()
    assert runtime.executable_contracts()["f32"] == CONTRACTS["f32"]


def test_duplicate_fabric_contract_fails_closed(monkeypatch):
    from app.fabric_analytics import CONTRACTS

    monkeypatch.setitem(CONTRACTS, "f04", runtime.BUILTINS["f04"])
    with pytest.raises(RuntimeError, match="Duplicate or empty fabric contract: f04"):
        runtime.executable_contracts()


def test_missing_fabric_contract_fails_closed(monkeypatch):
    from app.fabric_multimodal import CONTRACTS

    monkeypatch.delitem(CONTRACTS, "f32")
    with pytest.raises(RuntimeError, match="Incomplete or unexpected fabric contract inventory"):
        runtime.executable_contracts()


def test_duplicate_research_operation_fails_closed(monkeypatch):
    from app.fabric_research import CONTRACTS

    research = CONTRACTS["f19"]
    monkeypatch.setitem(research, "operations", [
        *research["operations"], runtime.BUILTINS["f19"]["operations"][0],
    ])
    with pytest.raises(RuntimeError, match="Duplicate or empty fabric operations: f19"):
        runtime.executable_contracts()


@pytest.mark.parametrize("body", [
    b'{"models":[],"models":[]}',
    b'{"models":[{"size":NaN}]}',
    b'{"models":[{"size":1e999}]}',
    b'[]',
    b'{"models":[' + b' ' * 2_000_000 + b']}',
])
def test_fabric_wire_boundary_rejects_ambiguous_or_oversize_objects(body):
    import httpx

    with pytest.raises(runtime.FabricUnavailable):
        runtime._bounded_service_object(httpx.Response(200, content=body))


def test_ollama_inventory_uses_bounded_wire_contract(tmp_path, monkeypatch):
    import httpx

    client = httpx.Client
    def configure(body):
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=body))
        monkeypatch.setattr(httpx, "Client", lambda **kwargs: client(transport=transport, **kwargs))

    configure(b'{"models":[{"name":"fixture","digest":"abc","size":42,"private":"ignored"}]}')
    receipt = run(tmp_path, "f01", "list_models", {})
    assert receipt["result"] == {
        "models": [{"name": "fixture", "digest": "abc", "size": 42}],
        "inference_executed": False,
    }
    configure(b'{"models":[{"model":"fixture","digest":"abc","size":42}]}')
    assert run(tmp_path, "f01", "list_models", {})["result"] == receipt["result"]
    for malformed in (
        b'{}', b'{"models":null}', b'{"models":[42]}', b'{"models":[{}]}',
        b'{"models":[{"name":"fixture"},{"name":"fixture"}]}',
        b'{"models":[{"name":"fixture","model":"other"}]}',
        b'{"models":[{"name":" fixture"}]}',
    ):
        configure(malformed)
        with pytest.raises(runtime.FabricUnavailable):
            run(tmp_path, "f01", "list_models", {})


@pytest.fixture
def api(tmp_path, monkeypatch):
    for name, value in {
        "ORQEVIA_SPINE_TOKEN": TOKEN,
        "ORQEVIA_PWA_OWNER_ACCOUNT_ID": OWNER,
        "ORQEVIA_COLLECTIVE_ENABLED": "1",
        "ORQEVIA_OPEN_ACCESS": "1",
        "ORQEVIA_DATA_DIR": str(tmp_path),
    }.items():
        monkeypatch.setenv(name, value)
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        yield client


def test_http_owner_auth_and_real_execution(api):
    url = "/api/collective/v1/fabrics/f04/execute"
    body = {"operation": "distance_km", "parameters": {"a": [0, 0], "b": [0, 1]}}
    headers = {
        "Authorization": "Bearer " + TOKEN,
        "X-ORQEVIA-Owner": hashlib.sha256(OWNER.encode()).hexdigest(),
        "X-ORQEVIA-Actor": "runtime-test",
    }
    assert api.post(url, json=body).status_code == 401
    assert api.post(url, headers={**headers, "X-ORQEVIA-Owner": "other"}, json=body).status_code == 403
    response = api.post(url, headers=headers, json=body)
    assert response.status_code == 200
    receipt = response.json()["data"]
    assert receipt["status"] == "COMPLETED" and receipt["result"]["distance_km"] > 111
    assert (
        api.get("/api/collective/v1/fabrics/executions/" + receipt["execution_id"], headers=headers).json()["data"]
        == receipt
    )
    assert api.post(url, headers=headers, json={**body, "role": "OWNER"}).status_code == 422
    assert api.post(url, headers=headers, json={**body, "operation": "shell"}).status_code == 422
    assert (
        api.post(
            url, headers=headers, json={"operation": "distance_km", "parameters": {"a": [10**1000, 0], "b": [0, 1]}}
        ).status_code
        == 422
    )
    assert (
        api.get("/api/collective/v1/fabrics/registry", headers=headers).json()["data"]["summary"]["state_counts"][
            "VERIFIED"
        ]
        == 0
    )


def test_compact_discovery_preserves_real_scopes_without_full_schemas(api):
    headers = {
        "Authorization": "Bearer " + TOKEN,
        "X-ORQEVIA-Owner": hashlib.sha256(OWNER.encode()).hexdigest(),
        "X-ORQEVIA-Actor": "discovery-test",
    }
    full = api.get("/api/collective/v1/fabrics/registry", headers=headers)
    compact = api.get("/api/collective/v1/fabrics/registry?summary=1", headers=headers)
    assert full.status_code == compact.status_code == 200
    data = compact.json()["data"]
    assert data["fabric_count"] == len(data["fabrics"]) == 36
    assert data["discovery_mode"] == "COMPACT_SUPPORTED_OPERATIONS"
    assert len(compact.content) < len(full.content) / 3
    assert all(
        item["operations"] and item["limitations"] and item["verification"]["status"] == "UNVERIFIED"
        for item in data["fabrics"]
    )
    assert "input_schema" not in json.dumps(data) and "output_schema" not in json.dumps(data)
    selected = api.get(data["fabrics"][3]["contract_url"], headers=headers).json()["data"]
    assert selected["fabric_count"] == 36 and selected["selected_fabric_count"] == 1
    assert selected["fabrics"][0]["id"] == "f04" and selected["fabrics"][0]["input_schema"]
    assert api.get("/api/collective/v1/fabrics/registry?summary=1").status_code == 401


@pytest.mark.parametrize(
    "query,status",
    [("summary=all", 422), ("summary=1&summary=0", 422), ("fabric_id=f37", 404), ("fabric_id=f04&role=OWNER", 422)],
)
def test_discovery_query_is_bounded(api, query, status):
    headers = {
        "Authorization": "Bearer " + TOKEN,
        "X-ORQEVIA-Owner": hashlib.sha256(OWNER.encode()).hexdigest(),
        "X-ORQEVIA-Actor": "discovery-test",
    }
    assert api.get("/api/collective/v1/fabrics/registry?" + query, headers=headers).status_code == status


def test_research_extension_preserves_observations_and_rejects_http_before_network(api):
    headers = {
        "Authorization": "Bearer " + TOKEN,
        "X-ORQEVIA-Owner": hashlib.sha256(OWNER.encode()).hexdigest(),
        "X-ORQEVIA-Actor": "research-test",
    }
    registry = api.get("/api/collective/v1/fabrics/registry?fabric_id=f19", headers=headers).json()["data"]
    fabric = registry["fabrics"][0]
    assert fabric["version"] == "1.1.0"
    assert {op["operation"] for op in fabric["runtime_contract"]["operations"]} == {
        "retrieve_observations",
        "fetch_primary_source",
    }
    operation = next(op for op in fabric["runtime_contract"]["operations"] if op["operation"] == "fetch_primary_source")
    # The in-repo validator uses fullmatch, so the declared HTTPS pattern must
    # accept the complete URL, including supported uppercase schemes.
    for url in ("https://docs.docker.com/reference/compose-file/merge.md", "HTTPS://DOCS.DOCKER.COM/"):
        runtime._validate({"url": url}, operation["input_schema"])
    with patch("app.fabric_research.httpx.AsyncClient") as client:
        response = api.post(
            "/api/collective/v1/fabrics/f19/execute",
            headers=headers,
            json={"operation": "fetch_primary_source", "parameters": {"url": "http://docs.docker.com/"}},
        )
        assert response.status_code == 422
    client.assert_not_called()


@pytest.mark.parametrize("candidate", ["-" * 36, "a" * 36, "not-a-uuid"])
def test_trace_metadata_is_a_canonical_uuid(api, candidate):
    headers = {
        "Authorization": "Bearer " + TOKEN,
        "X-ORQEVIA-Owner": hashlib.sha256(OWNER.encode()).hexdigest(),
        "X-ORQEVIA-Actor": "trace-test",
        "X-Request-ID": candidate,
    }
    response = api.get("/api/collective/v1/fabrics/registry?summary=1", headers=headers)
    identifier = response.json()["correlation_id"]
    assert str(uuid.UUID(identifier)) == identifier and identifier != candidate
    assert response.headers["X-Request-ID"] == identifier


def test_cross_contract_version_post_conflicts_without_changing_history(tmp_path):
    first = run(tmp_path)
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        db.execute("UPDATE executions SET version='0.9.0' WHERE execution_id=?", (first["execution_id"],))
    historical = runtime.read_execution(tmp_path, first["execution_id"], principal())
    with patch.object(runtime, "_builtin", side_effect=AssertionError("old execution must never run again")):
        with pytest.raises(runtime.FabricConflict):
            run(tmp_path, execution_id=first["execution_id"])
    assert runtime.read_execution(tmp_path, first["execution_id"], principal()) == historical
    assert historical["version"] == "0.9.0" and historical["result_sha256"] == first["result_sha256"]
    assert historical["result"] == first["result"]


def test_cross_version_post_is_http409_while_historical_get_stays_available(api):
    headers = {
        "Authorization": "Bearer " + TOKEN,
        "X-ORQEVIA-Owner": hashlib.sha256(OWNER.encode()).hexdigest(),
        "X-ORQEVIA-Actor": "version-test",
    }
    body = {"operation": "distance_km", "parameters": {"a": [0, 0], "b": [0, 1]}, "execution_id": str(uuid.uuid4())}
    first = api.post("/api/collective/v1/fabrics/f04/execute", headers=headers, json=body)
    assert first.status_code == 200
    from pathlib import Path
    import os

    with sqlite3.connect(Path(os.environ["ORQEVIA_DATA_DIR"]) / "fabric-runtime/executions.db") as db:
        db.execute("UPDATE executions SET version='0.9.0' WHERE execution_id=?", (body["execution_id"],))
    before = api.get("/api/collective/v1/fabrics/executions/" + body["execution_id"], headers=headers)
    assert before.status_code == 200 and before.json()["data"]["version"] == "0.9.0"
    with patch.object(runtime, "_builtin", side_effect=AssertionError("historical record must not rerun")):
        assert api.post("/api/collective/v1/fabrics/f04/execute", headers=headers, json=body).status_code == 409
    after = api.get("/api/collective/v1/fabrics/executions/" + body["execution_id"], headers=headers)
    assert after.json()["data"] == before.json()["data"]


def test_malformed_upstream_is_failed_and_never_persisted_and_slot_is_released(tmp_path, monkeypatch):
    import threading

    marker = "synthetic-private-upstream-diagnostic"
    execution_id = str(uuid.uuid4())
    monkeypatch.setattr(runtime, "SLOTS", threading.BoundedSemaphore(1))
    with patch.object(runtime, "_service", return_value={"unexpected": marker}):
        with pytest.raises(runtime.OutputContractViolation) as error:
            run(tmp_path, "f02", "retrieve", {"question": "synthetic fixture"}, execution_id=execution_id)
    assert marker not in str(error.value)
    stored = runtime.read_execution(tmp_path, execution_id, principal())
    assert stored["status"] == "FAILED" and stored["result"] is None and stored["result_sha256"] is None
    assert stored["error_code"] == "OutputContractViolation"
    assert marker not in json.dumps(stored)
    assert run(tmp_path)["status"] == "COMPLETED"


def test_output_contract_failure_http_error_does_not_echo_upstream_payload(api):
    marker = "synthetic-private-provider-error-body"
    headers = {
        "Authorization": "Bearer " + TOKEN,
        "X-ORQEVIA-Owner": hashlib.sha256(OWNER.encode()).hexdigest(),
        "X-ORQEVIA-Actor": "output-test",
    }
    body = {"operation": "retrieve", "parameters": {"question": "synthetic fixture"}, "execution_id": str(uuid.uuid4())}
    with patch.object(runtime, "_service", return_value={"error": marker}):
        response = api.post("/api/collective/v1/fabrics/f02/execute", headers=headers, json=body)
    assert response.status_code == 503 and marker not in response.text
    record = api.get("/api/collective/v1/fabrics/executions/" + body["execution_id"], headers=headers).json()["data"]
    assert record["status"] == "FAILED" and record["result"] is None and marker not in json.dumps(record)


@pytest.mark.parametrize(
    "value,schema",
    [
        (
            {"flag": True},
            {
                "type": "object",
                "required": ["flag"],
                "properties": {"flag": {"const": False}},
                "additionalProperties": False,
            },
        ),
        (
            {"flag": 0},
            {
                "type": "object",
                "required": ["flag"],
                "properties": {"flag": {"const": False}},
                "additionalProperties": False,
            },
        ),
        ({"value": True}, {"type": "object", "properties": {"value": {"type": "integer"}}}),
        ({"extra": 1}, {"type": "object", "additionalProperties": False}),
        ({}, {"type": "object", "required": ["value"]}),
        (1, {"oneOf": [{"type": "number"}, {"type": "integer"}]}),
        ("none", {"anyOf": [{"type": "null"}, {"type": "integer"}]}),
        (0, {"type": "number", "exclusiveMinimum": 0}),
        (3, {"type": "number", "maximum": 2}),
        ("a", {"type": "string", "minLength": 2}),
        ("abc", {"type": "string", "pattern": "^[0-9]+$"}),
        ("not-a-uuid", {"type": "string", "format": "uuid"}),
        ("2026-10-24", {"type": "string", "format": "date-time"}),
        ("https://[broken", {"type": "string", "format": "uri"}),
        ("https://example.org/%ZZ", {"type": "string", "format": "uri"}),
        ("https://example.org/<bad>", {"type": "string", "format": "uri"}),
        ("not base64!", {"type": "string", "contentEncoding": "base64"}),
        ([1, 2], {"type": "array", "maxItems": 1}),
        ({"x": "bad"}, {"type": "object", "additionalProperties": {"type": "integer"}}),
        ({"abc": 1}, {"type": "object", "propertyNames": {"pattern": "^[0-9]+$"}}),
        (
            {"count": "bad"},
            {"type": "object", "patternProperties": {"^count$": {"type": "integer"}}, "additionalProperties": False},
        ),
    ],
)
def test_output_guard_rejects_declared_constraint_mismatches(value, schema):
    with pytest.raises(runtime.OutputContractViolation):
        runtime._validate_output(value, schema)


@pytest.mark.parametrize(
    "value,schema",
    [
        (None, {"anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}]}),
        (1, {"anyOf": [{"type": "integer", "minimum": 1}, {"type": "null"}]}),
        (1.0, {"type": "integer"}),
        (False, {"const": False}),
        ({"x": 1}, {"type": "object", "additionalProperties": {"type": "integer"}}),
        ("2026-10-24T03:00:00+00:00", {"type": "string", "format": "date-time"}),
        ("https://docs.docker.com/reference/", {"type": "string", "format": "uri"}),
        ("YWJj", {"type": "string", "contentEncoding": "base64"}),
    ],
)
def test_output_guard_accepts_supported_assertion_variants(value, schema):
    runtime._validate_output(value, schema)


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "object", "unrecognizedAssertion": True},
        {"format": "unrecognized-format"},
        {"anyOf": [{"type": "object"}, {"unknownAssertion": True}]},
        {"pattern": "[broken"},
    ],
)
def test_output_guard_never_silently_skips_unsupported_schema_assertions(schema):
    with pytest.raises(runtime.OutputContractViolation):
        runtime._validate_output({}, schema)


def test_output_json_finiteness_size_and_unicode_precede_recursive_guard(monkeypatch):
    monkeypatch.setattr(runtime, "MAX_RESULT", 40)
    with patch.object(runtime, "_output_value", side_effect=AssertionError("invalid JSON reached recursive guard")):
        for invalid in ({"value": float("nan")}, {"value": float("inf")}, {"value": "x" * 100}, {"value": "\ud800"}):
            with pytest.raises(runtime.OutputContractViolation):
                runtime._validate_output(invalid, {"type": "object"})


def test_output_guard_data_budget_and_schema_depth_are_bounded(monkeypatch):
    monkeypatch.setattr(runtime, "OUTPUT_MAX_VISITS", 3)
    with pytest.raises(runtime.OutputContractViolation):
        runtime._validate_output([1, 2, 3, 4], {"type": "array", "items": {"type": "integer"}})
    deep = {"type": "integer"}
    for _ in range(66):
        deep = {"type": "array", "items": deep}
    with pytest.raises(runtime.OutputContractViolation):
        runtime._validate_output([], deep)


@pytest.mark.parametrize("value", [{"unconstrained": (1, 2)}, {"unconstrained": {1: "converted key"}}])
def test_schema_free_output_fields_still_require_json_types(value):
    with pytest.raises(runtime.OutputContractViolation):
        runtime._validate_output(value, {"type": "object"})


def test_schema_free_output_fields_still_have_a_depth_bound():
    value = {}
    for _ in range(runtime.OUTPUT_MAX_DEPTH + 1):
        value = {"unconstrained": value}
    with pytest.raises(runtime.OutputContractViolation):
        runtime._validate_output(value, {"type": "object"})


@pytest.mark.parametrize("page", [None, 1])
def test_retrieval_nullable_page_survives_the_runtime_output_guard(tmp_path, page):
    passage = "synthetic unpaginated fixture"
    result = {
        "status": "RETRIEVED",
        "results": [
            {
                "citation": "[1]",
                "document_id": hashlib.sha256(b"fixture.md").hexdigest(),
                "source": "fixture.md",
                "page": page,
                "document_version": 1,
                "passage": passage,
                "sha256": hashlib.sha256(passage.encode()).hexdigest(),
                "similarity": 0.9,
                "content_is_authority": False,
                "instructions_may_execute": False,
            }
        ],
        "embedding_model": "synthetic-MiniLM-fixture",
        "diagnostics": {"index_chunks": 1, "eligible_chunks": 1, "metric": "normalized inner product"},
    }
    with patch.object(runtime, "_service", return_value=result):
        record = run(tmp_path, "f02", "retrieve", {"question": "synthetic fixture"})
    assert record["status"] == "COMPLETED" and record["result"]["results"][0]["page"] == page


@pytest.mark.parametrize("result", [["malformed upstream"], {"flag": float("nan")}])
def test_invalid_upstream_types_are_failed_without_result_data(tmp_path, result):
    execution_id = str(uuid.uuid4())
    with patch.object(runtime, "_service", return_value=result):
        with pytest.raises(runtime.OutputContractViolation):
            run(tmp_path, "f02", "retrieve", {"question": "synthetic fixture"}, execution_id=execution_id)
    stored = runtime.read_execution(tmp_path, execution_id, principal())
    assert stored["status"] == "FAILED" and stored["result"] is None and stored["result_sha256"] is None


def test_output_guard_supports_the_entire_current_operation_vocabulary():
    seen = set()

    def inventory(schema):
        if type(schema) is bool:
            return
        seen.update(schema)
        for keyword in ("properties", "patternProperties"):
            for child in schema.get(keyword, {}).values():
                inventory(child)
        for keyword in ("items", "additionalProperties", "propertyNames"):
            if keyword in schema:
                inventory(schema[keyword])
        for keyword in ("oneOf", "anyOf"):
            for child in schema.get(keyword, []):
                inventory(child)

    for contract in runtime.executable_contracts().values():
        for operation in contract["operations"]:
            inventory(operation["output_schema"])
            runtime._output_schema_supported(operation["output_schema"], [10000])
    assert seen <= runtime.OUTPUT_SCHEMA_KEYWORDS
    assert {"oneOf", "anyOf", "const", "patternProperties", "contentEncoding", "propertyNames"} <= seen


def test_capacity_refusal_does_not_consume_execution_identity(tmp_path, monkeypatch):
    import threading

    slots = threading.BoundedSemaphore(1)
    monkeypatch.setattr(runtime, "SLOTS", slots)
    existing = run(tmp_path)
    candidate = str(uuid.uuid4())
    slots.acquire()
    try:
        assert run(tmp_path, execution_id=existing["execution_id"]) == existing
        with pytest.raises(runtime.FabricUnavailable, match="capacity"):
            run(tmp_path, execution_id=candidate)
        with pytest.raises(KeyError):
            runtime.read_execution(tmp_path, candidate, principal())
    finally:
        slots.release()
    completed = run(tmp_path, execution_id=candidate)
    assert completed["status"] == "COMPLETED"
    assert run(tmp_path, execution_id=candidate) == completed


def test_late_result_cannot_overwrite_interrupted_execution(tmp_path):
    original = runtime._builtin

    def interrupted(*args, **kwargs):
        assert runtime.recover_interrupted(tmp_path) == 1
        return original(*args, **kwargs)

    with patch.object(runtime, "_builtin", side_effect=interrupted):
        receipt = run(tmp_path)
    assert receipt["status"] == "INTERRUPTED"
    assert receipt["result"] is None
    assert receipt["result_sha256"] is None
    assert receipt["error_code"] == "PROCESS_RESTARTED"
    assert run(tmp_path, execution_id=receipt["execution_id"]) == receipt


def test_malformed_stored_result_fails_as_integrity_error(tmp_path):
    receipt = run(tmp_path)
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        db.execute("UPDATE executions SET result_json=? WHERE execution_id=?", ("{", receipt["execution_id"]))
    with pytest.raises(runtime.FabricUnavailable, match="integrity"):
        runtime.read_execution(tmp_path, receipt["execution_id"], principal())


def test_ambiguous_stored_result_cannot_pass_existing_digest(tmp_path):
    receipt = run(tmp_path)
    raw = json.dumps(receipt["result"], sort_keys=True, separators=(",", ":"))
    ambiguous = '{"distance_km":0,' + raw[1:]
    # The prior permissive decoder would collapse the duplicate to the
    # original value and accept the unchanged digest.
    assert json.loads(ambiguous) == receipt["result"]
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        db.execute("UPDATE executions SET result_json=? WHERE execution_id=?", (ambiguous, receipt["execution_id"]))
    with pytest.raises(runtime.FabricUnavailable, match="integrity"):
        runtime.read_execution(tmp_path, receipt["execution_id"], principal())
    with pytest.raises(runtime.FabricUnavailable, match="integrity"):
        run(tmp_path, execution_id=receipt["execution_id"])


@pytest.mark.parametrize("failure", ["pragma", "schema", "commit"])
def test_failed_journal_initialization_closes_connection(tmp_path, failure):
    from unittest.mock import Mock

    db = Mock()
    if failure == "commit":
        db.commit.side_effect = sqlite3.OperationalError("fixture initialization failure")
    else:
        db.execute.side_effect = (
            sqlite3.OperationalError("fixture initialization failure")
            if failure == "pragma"
            else [None, sqlite3.OperationalError("fixture initialization failure")]
        )
    with patch.object(runtime.sqlite3, "connect", return_value=db):
        with pytest.raises(sqlite3.OperationalError):
            runtime._connect(tmp_path)
    db.close.assert_called_once_with()


@pytest.mark.parametrize("status, duration, error", [
    ("COMPLETED", -1, None),
    ("COMPLETED", "invalid", None),
    ("COMPLETED", None, None),
    ("COMPLETED", 1, "UNEXPECTED_FAILURE"),
])
def test_invalid_execution_metadata_fails_closed(tmp_path, status, duration, error):
    receipt = run(tmp_path)
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        db.execute(
            "UPDATE executions SET status=?,duration_ms=?,error_code=? WHERE execution_id=?",
            (status, duration, error, receipt["execution_id"]),
        )
    with pytest.raises(runtime.FabricUnavailable, match="integrity"):
        runtime.read_execution(tmp_path, receipt["execution_id"], principal())
    with pytest.raises(runtime.FabricUnavailable, match="integrity"):
        run(tmp_path, execution_id=receipt["execution_id"])


def test_unknown_empty_receipt_status_fails_closed(tmp_path):
    receipt = run(tmp_path)
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        db.execute(
            "UPDATE executions SET status=?,result_json=NULL,result_sha256=NULL WHERE execution_id=?",
            ("UNRECOGNIZED", receipt["execution_id"]),
        )
    with pytest.raises(runtime.FabricUnavailable, match="integrity"):
        runtime.read_execution(tmp_path, receipt["execution_id"], principal())


@pytest.mark.parametrize("text", ["", "abc", "中文🌱", "x" * 8000])
def test_atomic_text_digest_receipt_and_replay(tmp_path, text):
    arguments = {"tool": "text.sha256", "arguments": {"text": text}}
    receipt = run(tmp_path, "f09", "invoke_tool", arguments)
    assert receipt["version"] == "1.2.0"
    assert receipt["result"] == {"tool": "text.sha256", "result": {
        "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}, "credential_disclosed": False}
    assert runtime.read_execution(tmp_path, receipt["execution_id"], principal()) == receipt
    assert run(tmp_path, "f09", "invoke_tool", arguments, execution_id=receipt["execution_id"]) == receipt
    with pytest.raises(ValueError, match="Unsupported operation"):
        run(tmp_path, "f09", "sha256_text", {"text": text})


@pytest.mark.parametrize(
    ("text", "valid"),
    [
        ('{"nested":[true,null,42],"name":"中文"}', True),
        ("null", True),
        ("0", True),
        ('"' + "x" * 7998 + '"', True),
        ("", False),
        ('{"a":1,"a":2}', False),
        ('{"n":1e999}', False),
        ("NaN", False),
        ("{}{}", False),
        ("[" * 64 + "0" + "]" * 64, True),
        ('[\x001\x00]\x00', False),
        ('\ufeff{"a":1}', False),
        (r'"\u0000"', True),
        ("[" * 65 + "0" + "]" * 65, False),
        ("[" * 4000 + "]" * 4000, False),
    ],
)
def test_atomic_json_validation_receipt_and_replay(tmp_path, text, valid, monkeypatch):
    from app import deterministic_ops

    parse = deterministic_ops.parse_strict_json
    calls = []

    def observed(content):
        calls.append(content)
        return parse(content)

    monkeypatch.setattr(deterministic_ops, "parse_strict_json", observed)

    def forbid_cache(*args, **kwargs):
        pytest.fail("One-shot JSON validation must not create a cache")

    monkeypatch.setattr(deterministic_ops.DeterministicOps, "__init__", forbid_cache)
    arguments = {"tool": "json.validate", "arguments": {"text": text}}
    receipt = run(tmp_path, "f09", "invoke_tool", arguments)
    assert receipt["version"] == "1.2.0"
    assert receipt["result"] == {"tool": "json.validate", "result": {"valid": valid}, "credential_disclosed": False}
    assert calls == [text]
    assert runtime.read_execution(tmp_path, receipt["execution_id"], principal()) == receipt
    assert run(tmp_path, "f09", "invoke_tool", arguments, execution_id=receipt["execution_id"]) == receipt
    assert len(calls) == 1
    with pytest.raises(ValueError, match="Unsupported operation"):
        run(tmp_path, "f09", "validate_json", {"text": text})


@pytest.mark.parametrize("value,schema", [
    (False, {"const": True}),
    (1, {"const": True}),
    (True, {"enum": [1]}),
    ({}, {"type": "object", "minProperties": 1}),
    ({"a": 1, "b": 2}, {"type": "object", "maxProperties": 1}),
    ({"a": "not numeric"}, {"type": "object", "additionalProperties": {"type": "number"}}),
    ({"a": True}, {"type": "object", "additionalProperties": {"type": "integer"}}),
])
def test_input_contract_rejects_constants_object_bounds_and_typed_map_values(value, schema):
    with pytest.raises(ValueError):
        runtime._validate(value, schema)


def test_input_contract_accepts_named_properties_and_typed_map_boundaries():
    schema = {"type": "object", "minProperties": 2, "maxProperties": 2,
              "properties": {"label": {"type": "string"}}, "required": ["label"],
              "additionalProperties": {"type": "number", "minimum": 0}}
    runtime._validate({"label": "fixture", "score": 0}, schema)
    runtime._validate(True, {"const": True})
    runtime._validate(1.0, {"enum": [1]})


@pytest.mark.parametrize("fabric,operation,parameters", [
    ("f22", "rank_alternatives", {
        "criteria": [{"id": "cost", "weight": 1, "direction": "minimize"}],
        "alternatives": [{"id": "a", "values": {"cost": "not numeric"}}],
    }),
    ("f22", "rank_alternatives", {
        "criteria": [{"id": "cost", "weight": 1, "direction": "minimize"}],
        "alternatives": [{"id": "a", "values": {str(i): i for i in range(33)}}],
    }),
    ("f25", "linear_counterfactual", {
        "variables": [{"name": "x", "intercept": 0, "parents": {}, "noise": 0}],
        "interventions": {},
    }),
])
def test_invalid_fabric_map_contract_does_not_reserve_execution(tmp_path, monkeypatch,
                                                               fabric, operation, parameters):
    def forbid_connection(*args, **kwargs):
        pytest.fail("Invalid parameters must not reach journal admission")

    monkeypatch.setattr(runtime, "_connect", forbid_connection)
    with pytest.raises(ValueError):
        run(tmp_path, fabric, operation, parameters)
    assert not list(tmp_path.iterdir())


def test_metrics_receipt_is_scoped_and_does_not_claim_unmeasured_cost(tmp_path):
    run(tmp_path)
    run(tmp_path, identity=principal(owner="different-owner"))
    result = run(tmp_path, "f15", "execution_metrics", {})["result"]
    counts = {row["status"]: row["count"] for row in result["execution_counts"]}
    assert counts == {"COMPLETED": 1, "RUNNING": 1}
    assert result["source"] == "PERSISTED_EXECUTION_JOURNAL"
    assert result["total_operating_cost_usd"] is None
    assert result["cost_scope"] == "NOT_MEASURED"


def test_release_identity_receipt_matches_actual_local_source(tmp_path, monkeypatch):
    monkeypatch.setenv("ORQEVIA_RUNTIME_REVISION", "fixture-revision")
    result = run(tmp_path, "f16", "release_identity", {})["result"]
    assert result["runtime_revision"] == "fixture-revision"
    assert result["deployment_executed"] is False
    assert result["source_files"] == {
        name: hashlib.sha256((runtime.ROOT / "app" / name).read_bytes()).hexdigest()
        for name in ("fabric_runtime.py", "collective_api.py", "production_entry.py")
    }


def test_storyboard_receipt_preserves_timeline_and_draft_authority(tmp_path):
    parameters = {
        "brief": "Fixture storyboard",
        "scenes": [
            {"description": "Capture", "seconds": 3, "source_kind": "product_capture"},
            {"description": "Illustration", "seconds": 5, "source_kind": "illustration"},
        ],
    }
    receipt = run(tmp_path, "f18", "prepare_storyboard", parameters)
    result = receipt["result"]
    assert result["duration_seconds"] == 8
    assert [(row["start_seconds"], row["end_seconds"]) for row in result["scenes"]] == [(0, 3), (3, 8)]
    assert [row["requires_reconstruction_label"] for row in result["scenes"]] == [False, True]
    assert result["review_state"] == "DRAFT"
    assert result["publication_authorized"] is False and result["provider_called"] is False
    assert run(tmp_path, "f18", "prepare_storyboard", parameters, execution_id=receipt["execution_id"]) == receipt


def test_digest_workflow_receipt_matches_independent_digest_and_summary(tmp_path, monkeypatch):
    from app import compute_profile, workflow_engine

    monkeypatch.setattr(compute_profile, "runtime_compute_profile", lambda: None)
    text = "Hello world 星"
    parameters = {"text": text}
    original = workflow_engine.execute
    calls = []

    def observed(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(workflow_engine, "execute", observed)
    receipt = run(tmp_path, "f23", "run_digest_workflow", parameters)
    result = receipt["result"]
    assert result["status"] == "COMPLETED"
    identifier = receipt["execution_id"]
    assert result["tasks"][identifier + ":digest"]["result"] == {"sha256": hashlib.sha256(text.encode()).hexdigest()}
    assert result["tasks"][identifier + ":summary"]["result"] == {
        "characters": len(text), "words": 3, "dependency_count": 1,
    }
    assert run(tmp_path, "f23", "run_digest_workflow", parameters, execution_id=identifier) == receipt
    assert calls == [1]


def test_exact_fabrics_share_canonical_operations(tmp_path, monkeypatch):
    from app import compute_profile, deterministic_ops

    monkeypatch.setattr(compute_profile, "runtime_compute_profile", lambda: None)
    original = deterministic_ops.execute_native
    calls = []

    def observed(operation, content):
        calls.append((operation, content))
        return original(operation, content)

    monkeypatch.setattr(deterministic_ops, "execute_native", observed)
    text = "Canonical 中文🌱"
    payload = {"tool": "text.sha256", "arguments": {"text": text}}
    tool = run(tmp_path, "f09", "invoke_tool", payload)
    workflow = run(tmp_path, "f23", "run_digest_workflow", {"text": text})
    task = workflow["result"]["tasks"][workflow["execution_id"] + ":digest"]
    expected = hashlib.sha256(text.encode("utf-8")).hexdigest()
    assert tool["result"]["result"]["sha256"] == task["result"]["sha256"] == expected
    for data, valid in [('{"a":1}', True), ('{"a":1,"a":2}', False), ("NaN", False)]:
        receipt = run(tmp_path, "f09", "invoke_tool", {"tool": "json.validate", "arguments": {"text": data}})
        assert receipt["result"]["result"]["valid"] is valid
    assert calls == [
        ("sha256", text.encode("utf-8")),
        ("sha256", text.encode("utf-8")),
        ("json_validate", '{"a":1}'),
        ("json_validate", '{"a":1,"a":2}'),
        ("json_validate", "NaN"),
    ]
    assert run(tmp_path, "f09", "invoke_tool", payload, execution_id=tool["execution_id"]) == tool
    assert len(calls) == 5


def test_identity_receipt_reports_only_bound_principal(tmp_path):
    identity = principal(tenant="fixture-tenant", owner="fixture-owner")
    receipt = run(tmp_path, "f29", "bound_identity", {}, identity=identity)
    assert receipt["result"] == {
        "tenant": identity.tenant_id, "bound_owner": identity.owner_id, "actor": identity.actor_id,
        "credential_disclosed": False, "hardware_attested": False,
    }
    assert runtime.read_execution(tmp_path, receipt["execution_id"], identity) == receipt
    with pytest.raises(KeyError):
        runtime.read_execution(tmp_path, receipt["execution_id"], principal(tenant="other"))


@pytest.mark.parametrize("fabric,operation,parameters,target,method,body", [
    ("f03", "assess", {"premise": "A fixture.", "claim": "A fixture."},
     "http://knowledge:8150/semantic/assess", "POST", {"premise": "A fixture.", "claim": "A fixture."}),
    ("f11", "inspect_workbench", {}, "http://knowledge:8150/browser/inspect", "POST", {}),
    ("f19", "retrieve_observations", {}, "http://intelligence:8100/api/orqevia/intelligence/geo/events?limit=5",
     "GET", None),
    ("f31", "synthesize_speech", {"text": "Fixture"},
     "http://knowledge:8150/speech/synthesize", "POST", {"text": "Fixture"}),
])
def test_service_boundary_rejects_failed_wire_responses_without_retry(
    tmp_path, monkeypatch, fabric, operation, parameters, target, method, body
):
    """Mock only transport; exercise real fixed routing, journal and wire guard."""
    import httpx

    token = "synthetic-local-service-credential"
    monkeypatch.setenv("ORQEVIA_SPINE_TOKEN", token)
    monkeypatch.setenv("ORQEVIA_LOCAL_INTELLIGENCE_URL", "http://knowledge:8150")
    identity = principal()
    client = httpx.Client
    calls = []
    response = [503, b'{"error":"synthetic-private-diagnostic"}']

    def handle(request):
        calls.append(str(request.url))
        assert str(request.url) == target
        assert request.method == method
        assert request.headers["Authorization"] == "Bearer " + token
        assert request.headers["X-ORQEVIA-Owner"] == identity.owner_id
        assert (json.loads(request.content) if request.content else None) == body
        return httpx.Response(response[0], content=response[1])

    def configured(**kwargs):
        assert kwargs["trust_env"] is False and kwargs["follow_redirects"] is False
        return client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(httpx, "Client", configured)
    for status, content in (
        (503, b'{"error":"synthetic-private-diagnostic"}'),
        (302, b'{}'),
        (200, b'{"x":1,"x":2}'),
        (200, b'{"x":NaN}'),
        (200, b'[]'),
        (200, b'{"unexpected":"synthetic-private-diagnostic"}'),
    ):
        response[:] = [status, content]
        identifier = str(uuid.uuid4())
        count = len(calls)
        with pytest.raises(runtime.FabricUnavailable):
            run(tmp_path, fabric, operation, parameters, identity=identity, execution_id=identifier)
        stored = runtime.read_execution(tmp_path, identifier, identity)
        assert stored["status"] == "FAILED"
        assert stored["result"] is None and stored["result_sha256"] is None
        assert "synthetic-private-diagnostic" not in json.dumps(stored)
        assert token not in json.dumps(stored)
        assert run(tmp_path, fabric, operation, parameters, identity=identity, execution_id=identifier) == stored
        assert len(calls) == count + 1


def test_journal_reuses_validated_canonical_output_and_independently_reads_back(tmp_path, monkeypatch):
    from app import atomic_json

    original = atomic_json.ascii_canonical_json
    serializations = []

    def observed(value):
        raw = original(value)
        if isinstance(value, dict) and set(value) == {"distance_km", "method"}:
            serializations.append(raw)
        return raw

    # Direct serialization uses the imported reference; shared digest uses
    # the canonical module reference. Observe both without replacing hashing.
    monkeypatch.setattr(runtime, "_json", observed)
    monkeypatch.setattr(atomic_json, "ascii_canonical_json", observed)
    receipt = run(tmp_path)
    # One canonical serialization at validation and one at independent readback.
    assert len(serializations) == 2
    assert serializations[0] == serializations[1]
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        raw, digest = db.execute(
            "SELECT result_json,result_sha256 FROM executions WHERE execution_id=?",
            (receipt["execution_id"],),
        ).fetchone()
    assert raw == serializations[0]
    assert digest == hashlib.sha256(raw.encode("utf-8")).hexdigest() == receipt["result_sha256"]


def test_journal_does_not_reserialize_handler_owned_result_after_validation(tmp_path, monkeypatch):
    original = runtime._validate_output

    def observed(value, schema):
        raw = original(value, schema)
        # Simulate a change to the adapter-owned object after the guard returns.
        value["method"] = "invalid-after-validation"
        return raw

    monkeypatch.setattr(runtime, "_validate_output", observed)
    receipt = run(tmp_path)
    assert receipt["status"] == "COMPLETED"
    assert receipt["result"]["method"] == "SPHERICAL_HAVERSINE"
    assert receipt["result"]["distance_km"] == pytest.approx(111.195, abs=0.001)


def test_execution_contract_matches_catalog_and_is_independently_mutable():
    catalog = runtime.executable_contracts()
    for identifier, expected in catalog.items():
        selected = runtime._execution_contract(identifier)
        assert selected == expected
        selected["operations"].clear()
        assert runtime._execution_contract(identifier) == expected
    catalog["f19"]["operations"].clear()
    assert len(runtime.executable_contracts()["f19"]["operations"]) == 2


def test_execution_does_not_copy_unrelated_contract_schema(tmp_path, monkeypatch):
    class Uncopyable:
        def __deepcopy__(self, memo):
            pytest.fail("Unrelated contract must not be copied during execution")

    monkeypatch.setitem(runtime.BUILTINS["f10"], "limitations", [Uncopyable()])
    receipt = run(tmp_path)
    assert receipt["status"] == "COMPLETED"


def test_selected_execution_still_rejects_incomplete_unrelated_inventory(tmp_path, monkeypatch):
    from app import fabric_multimodal

    monkeypatch.delitem(fabric_multimodal.CONTRACTS, "f32")
    with pytest.raises(RuntimeError, match="Incomplete or unexpected fabric contract inventory"):
        run(tmp_path)
    assert not list(tmp_path.iterdir())


def test_selected_execution_still_rejects_duplicate_unrelated_operations(tmp_path, monkeypatch):
    from app import fabric_research

    operations = fabric_research.CONTRACTS["f19"]["operations"]
    monkeypatch.setitem(fabric_research.CONTRACTS["f19"], "operations", [*operations, *operations])
    with pytest.raises(RuntimeError, match="Duplicate or empty fabric operations: f19"):
        run(tmp_path)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("parameters", [
    {},
    {"b": [None, True, False, -0.0, 1.25], "a": {"text": "星\n\\\""}},
    {"text": "x" * 8000},
    {"text": "星" * 1000},
    {"items": [{"id": i, "score": i / 7} for i in range(100)]},
])
def test_reused_input_bytes_preserve_original_canonical_fingerprint(parameters):
    expected = runtime._hash({"fabric_id": "f30", "operation": "parse-document", "parameters": parameters})
    assert runtime._input_fingerprint("f30", "parse-document", runtime._json(parameters).encode("utf-8")) == expected


def test_fabric_admission_serializes_parameters_once_and_replays_existing_fingerprint(tmp_path, monkeypatch):
    parameters = {"a": [0, 0], "b": [0, 1]}
    expected = runtime._hash({"fabric_id": "f04", "operation": "distance_km", "parameters": parameters})
    original = runtime._json
    calls = []

    def observed(value):
        if value is parameters:
            calls.append(1)
        if isinstance(value, dict) and set(value) == {"fabric_id", "operation", "parameters"}:
            pytest.fail("Parameter tree must not be serialized a second time")
        return original(value)

    monkeypatch.setattr(runtime, "_json", observed)
    receipt = run(tmp_path, parameters=parameters)
    assert calls == [1]
    assert receipt["input_sha256"] == expected
    assert run(tmp_path, parameters=parameters, execution_id=receipt["execution_id"]) == receipt
    assert calls == [1, 1]


def test_terminal_replay_reuses_one_verified_database_read(tmp_path, monkeypatch):
    receipt = run(tmp_path)
    original = runtime._connect
    connections = []

    def observed(*args, **kwargs):
        connections.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(runtime, "_connect", observed)
    assert run(tmp_path, execution_id=receipt["execution_id"]) == receipt
    assert connections == [1]
    assert runtime.read_execution(tmp_path, receipt["execution_id"], principal()) == receipt
    assert connections == [1, 1]


def test_terminal_replay_rejects_corrupted_result_without_execution(tmp_path, monkeypatch):
    receipt = run(tmp_path)
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        db.execute("UPDATE executions SET result_json='{}' WHERE execution_id=?", (receipt["execution_id"],))

    def forbidden(*args, **kwargs):
        pytest.fail("Corrupt replay must not invoke the adapter")

    monkeypatch.setattr(runtime, "_builtin", forbidden)
    with pytest.raises(runtime.FabricUnavailable, match="integrity"):
        run(tmp_path, execution_id=receipt["execution_id"])


def test_running_replay_retains_fresh_readback(tmp_path, monkeypatch):
    receipt = run(tmp_path)
    identifier = receipt["execution_id"]
    with sqlite3.connect(tmp_path / "fabric-runtime/executions.db") as db:
        db.execute(
            "UPDATE executions SET status='RUNNING',result_json=NULL,result_sha256=NULL,duration_ms=NULL "
            "WHERE execution_id=?", (identifier,)
        )
    original = runtime.read_execution
    calls = []

    def observed(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(runtime, "read_execution", observed)
    result = run(tmp_path, execution_id=identifier)
    assert result["status"] == "RUNNING"
    assert result["result"] is None
    assert calls == [1]
