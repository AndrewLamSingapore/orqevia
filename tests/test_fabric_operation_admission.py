"""Operation-wide rejection tests; no live provider or adapter activation."""

import uuid

import pytest

from app import fabric_runtime as runtime
from app.collective_intelligence import CollectivePrincipal


CONTRACTS = runtime.executable_contracts()
OPERATIONS = [
    (fabric, operation["operation"], operation["input_schema"])
    for fabric, contract in sorted(CONTRACTS.items())
    for operation in contract["operations"]
]


def test_complete_operation_inventory():
    assert set(CONTRACTS) == {f"f{index:02d}" for index in range(1, 37)}
    assert len(OPERATIONS) == len({(fabric, operation) for fabric, operation, _ in OPERATIONS}) == 43
    assert all(schema["type"] == "object" and schema["additionalProperties"] is False
               for _, _, schema in OPERATIONS)


@pytest.mark.parametrize("fabric,operation,schema", OPERATIONS,
                         ids=[f"{fabric}:{operation}" for fabric, operation, _ in OPERATIONS])
def test_every_operation_rejects_invalid_admission_without_journal(tmp_path, monkeypatch,
                                                                  fabric, operation, schema):
    principal = CollectivePrincipal("fixture-tenant", "fixture-owner", "fixture-actor",
                                    roles=frozenset({"OWNER"}))

    def forbid_connection(*args, **kwargs):
        pytest.fail("Invalid request reached execution journal")

    monkeypatch.setattr(runtime, "_connect", forbid_connection)
    invalid_inputs = [None, [], "not-an-object", {"unregistered_fixture_field": True}]
    if schema.get("required"):
        invalid_inputs.append({})
    for parameters in invalid_inputs:
        with pytest.raises(ValueError):
            runtime.execute_fabric(fabric, operation, parameters, principal=principal,
                                   data_root=tmp_path, execution_id=str(uuid.uuid4()))
    assert not list(tmp_path.iterdir())
