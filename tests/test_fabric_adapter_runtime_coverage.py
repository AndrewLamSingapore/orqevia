"""Exercise deterministic adapter operations through the durable fabric runtime.

These synthetic checks establish dispatch, output-contract and receipt parity,
not live service readiness, model quality or production hardware performance.
"""

from copy import deepcopy
import hashlib
import json

import pytest

from app import fabric_analytics, fabric_foundations, fabric_multimodal, fabric_runtime
from tests.test_fabric_analytics import EXAMPLES
from tests.test_fabric_foundations import entity, policy_payload
from tests.test_fabric_multimodal import payload, png
from tests.test_fabric_runtime import principal, run


ANALYTICS = [
    (identifier, fabric_analytics.CONTRACTS[identifier]["operations"][0]["operation"], value)
    for identifier, value in EXAMPLES.items()
]
FOUNDATIONS = [
    ("f13", "scan-text", {"text": "ordinary fixture"}),
    ("f28", "redact-text", {"text": "person@example.org"}),
    ("f28", "minimize-record", {"record": {"name": "fixture", "unused": "x"}, "allow_fields": ["name"]}),
    ("f30", "parse-document", {"format": "json", "text": '{"a":1}'}),
    ("f30", "compare-documents", {"format": "json", "left": '{"a":1}', "right": '{ "a": 1 }'}),
    ("f36", "evaluate-policy-cases", policy_payload()),
]
MULTIMODAL = [
    ("f17", "image.inspect", payload(png())),
    ("f17", "document.inspect", {"text": "synthetic fixture"}),
    ("f32", "image.measure", payload(png())),
]
GRAPH = {("f20", operation) for operation in ("upsert-entities", "add-relationships", "query")}

# The remaining operations have separate runtime/service boundaries. This list
# is a coverage classification, not a declaration that their live tests pass.
OTHER_BOUNDARIES = {
    ("f01", "list_models"),
    ("f02", "retrieve"),
    ("f03", "assess"),
    ("f04", "distance_km"),
    ("f05", "verify_latest_projection"),
    ("f06", "reference_infer"),
    ("f07", "observe_governed_execution"),
    ("f08", "queue_metrics"),
    ("f09", "invoke_tool"),
    ("f10", "inspect_deployed_module"),
    ("f11", "inspect_workbench"),
    ("f12", "verify_execution_integrity"),
    ("f14", "store_context"),
    ("f14", "search_context"),
    ("f15", "execution_metrics"),
    ("f16", "release_identity"),
    ("f18", "prepare_storyboard"),
    ("f19", "retrieve_observations"),
    ("f19", "fetch_primary_source"),
    ("f23", "run_digest_workflow"),
    ("f24", "evaluate_tool_permission"),
    ("f29", "bound_identity"),
    ("f31", "synthesize_speech"),
    ("f33", "edge_telemetry"),
}


def test_every_registered_operation_has_an_explicit_qualification_boundary():
    declared = {
        (identifier, op["operation"])
        for identifier, contract in fabric_runtime.executable_contracts().items()
        for op in contract["operations"]
    }
    adapters = {(identifier, operation) for identifier, operation, _ in ANALYTICS + FOUNDATIONS + MULTIMODAL} | GRAPH
    assert len(adapters) == 19
    assert len(OTHER_BOUNDARIES) == 24
    assert not adapters & OTHER_BOUNDARIES
    assert declared == adapters | OTHER_BOUNDARIES


def assert_receipt(tmp_path, identifier, operation, value, *, identity=None):
    identity = identity or principal()
    before = deepcopy(value)
    receipt = run(tmp_path, identifier, operation, value, identity=identity)
    assert value == before
    assert receipt["status"] == "COMPLETED"
    assert receipt["fabric_id"] == identifier and receipt["operation"] == operation
    assert (
        receipt["result_sha256"]
        == hashlib.sha256(
            json.dumps(receipt["result"], sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ).hexdigest()
    )
    assert fabric_runtime.read_execution(tmp_path, receipt["execution_id"], identity) == receipt
    replay = run(tmp_path, identifier, operation, value, identity=identity, execution_id=receipt["execution_id"])
    assert replay == receipt
    for outsider in (principal(owner="receipt-outsider"), principal(tenant="receipt-outsider")):
        with pytest.raises(KeyError):
            fabric_runtime.read_execution(tmp_path, receipt["execution_id"], outsider)
    return receipt["result"]


@pytest.mark.parametrize("identifier,operation,value", ANALYTICS + FOUNDATIONS + MULTIMODAL)
def test_deterministic_adapter_dispatch_and_receipt_parity(tmp_path, monkeypatch, identifier, operation, value):
    # The separate adapter tests provide independent arithmetic and domain
    # oracles; here we check the real central execution and durable receipt.
    if identifier in fabric_analytics.CONTRACTS:
        expected = fabric_analytics.execute(identifier, operation, deepcopy(value))
    elif identifier in fabric_foundations.CONTRACTS:
        expected = fabric_foundations.execute(identifier, operation, deepcopy(value), data_root=tmp_path / "oracle")
    else:
        expected = fabric_multimodal.execute(identifier, operation, deepcopy(value))
    adapter = (fabric_analytics if identifier in fabric_analytics.CONTRACTS else
               fabric_foundations if identifier in fabric_foundations.CONTRACTS else fabric_multimodal)
    original = adapter.execute
    calls = []

    def observed(*args, **kwargs):
        calls.append(args[:2])
        return original(*args, **kwargs)

    monkeypatch.setattr(adapter, "execute", observed)
    assert assert_receipt(tmp_path / "runtime", identifier, operation, value) == expected
    assert calls == [(identifier, operation)]


def test_financial_fabric_delivers_without_full_team_or_queue(tmp_path, monkeypatch):
    from app import project_workflows

    def forbidden(*args, **kwargs):
        pytest.fail("Deterministic financial computation must not start the full-team workflow or queue")

    monkeypatch.setattr(project_workflows, "_live_queue", forbidden)
    monkeypatch.setattr(project_workflows.ProjectWorkflowService, "create", forbidden)
    value = {
        "inputs": {"revenue": 10, "rent": 0, "salaries": 0, "inventory": 1,
                   "utilities": 0, "marketing": 0.1, "other_expenses": 0},
        "parameters": {"inventory_reduction_percent": 10,
                       "marketing_increase_percent": 0, "revenue_lift_percent": 0.01},
        "currency": "USD",
    }
    result = assert_receipt(tmp_path, "f34", "financial_scenarios", value)
    # S3 is slightly better than S1 before rounding, even though both show 9.00.
    assert result["ranking"][:2] == ["S3", "S1"]
    assert result["best_modelled_scenario"] == "S3"
    assert result["currency"] == "USD"
    assert result["baseline"]["monthly_profit"] == 8.9


def test_graph_runtime_persistence_and_owner_tenant_isolation(tmp_path, monkeypatch):
    original = fabric_foundations.execute
    calls = []

    def observed(*args, **kwargs):
        calls.append(args[:2])
        return original(*args, **kwargs)

    monkeypatch.setattr(fabric_foundations, "execute", observed)
    first = entity("fixture:first", "First")
    second = entity("fixture:second", "Second")
    inserted = assert_receipt(tmp_path, "f20", "upsert-entities", {"entities": [first, second]})
    assert [row["version"] for row in inserted["entities"]] == [1, 1]
    relation = {
        "source": first["id"],
        "predicate": "references",
        "target": second["id"],
        "provenance": first["provenance"],
    }
    added = assert_receipt(tmp_path, "f20", "add-relationships", {"relationships": [relation]})
    observed = assert_receipt(tmp_path, "f20", "query", {"entity_id": first["id"]})
    assert observed["entities"][0]["id"] == first["id"]
    assert observed["relationships"][0]["id"] == added["relationship_ids"][0]
    assert observed["provenance_status"] == "USER_SUPPLIED_UNVERIFIED"
    for identity in (principal(owner="other"), principal(tenant="other")):
        isolated = assert_receipt(tmp_path, "f20", "query", {}, identity=identity)
        assert isolated["entities"] == [] and isolated["relationships"] == []
    assert calls == [("f20", "upsert-entities"), ("f20", "add-relationships"),
                     ("f20", "query"), ("f20", "query"), ("f20", "query")]
