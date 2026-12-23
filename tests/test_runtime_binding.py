import hashlib
from copy import deepcopy

import pytest

from scripts.verify_runtime_binding import verify


def fixture():
    approved = {
        "host_id": "fixture-host",
        "image_id": "sha256:" + "1" * 64,
        "volume": "fixture-models",
        "manifest_sha256": "2" * 64,
    }
    generation = {"boot_id": "boot-fixture", "container_id": "3" * 64, "pid": 12, "started_ns": 10, "restart_count": 0}
    before = {**approved, **generation, "model_path": "/root/.ollama/models", "read_only": True, "observed_ns": 20}
    after = {**before, "observed_ns": 50}
    attempt = {
        "job_id": "fixture-job",
        "attempt": 1,
        "provider": "ollama-fast",
        "route": "/api/chat",
        "request_wire_sha256": hashlib.sha256(b'{"fixture":true}').hexdigest(),
    }
    observed = {
        **attempt,
        **generation,
        "host_id": approved["host_id"],
        "request_ns": 30,
        "response_ns": 40,
        "response_sha256": hashlib.sha256(b"fixture response").hexdigest(),
    }
    return approved, before, after, attempt, observed


def test_matching_fixture_never_grants_authority():
    evidence = fixture()
    receipt = verify(*evidence, max_window_ns=30)
    assert receipt == verify(*deepcopy(evidence), max_window_ns=30)
    assert receipt["scope"] == "OFFLINE_RUNTIME_BINDING_CONSISTENCY_ONLY"
    assert receipt["execution_authority"] is False and receipt["model_provenance_verified"] is False
    assert len(receipt["binding_sha256"]) == 64
    evidence[4]["response_sha256"] = "f" * 64
    assert verify(*evidence, max_window_ns=30)["binding_sha256"] != receipt["binding_sha256"]


@pytest.mark.parametrize(
    "index,key,value",
    [
        (1, "host_id", "other"),
        (2, "image_id", "sha256:" + "f" * 64),
        (2, "volume", "other"),
        (2, "manifest_sha256", "f" * 64),
        (1, "model_path", "/alternate"),
        (2, "read_only", False),
        (1, "read_only", 1),
        (2, "boot_id", "rebooted"),
        (2, "container_id", "f" * 64),
        (2, "pid", 13),
        (2, "started_ns", 11),
        (2, "restart_count", 1),
        (4, "host_id", "other"),
        (4, "container_id", "f" * 64),
        (4, "job_id", "other"),
        (4, "attempt", 2),
        (4, "attempt", True),
        (4, "provider", "other"),
        (4, "route", "/api/embeddings"),
        (4, "request_wire_sha256", "f" * 64),
        (4, "response_sha256", "invalid"),
        (4, "request_ns", 19),
        (4, "response_ns", 51),
        (4, "response_ns", 29),
        (2, "observed_ns", 51),
        (3, "attempt", 0),
        (0, "image_id", "mutable:latest"),
    ],
)
def test_mismatched_evidence_rejected(index, key, value):
    evidence = fixture()
    evidence[index][key] = value
    with pytest.raises(ValueError):
        verify(*evidence, max_window_ns=30)


def test_legacy_receipt_and_unexpected_field_rejected():
    evidence = fixture()
    del evidence[3]["request_wire_sha256"]
    with pytest.raises(ValueError):
        verify(*evidence, max_window_ns=30)
    evidence = fixture()
    evidence[4]["execution_authority"] = True
    with pytest.raises(ValueError):
        verify(*evidence, max_window_ns=30)
