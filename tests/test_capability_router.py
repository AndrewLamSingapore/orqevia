import json

import pytest

from app.capability_router import CapabilityBackend, load_capability_profiles, select_capability_route


def profiles():
    return load_capability_profiles()


@pytest.mark.parametrize("capability", ["reasoning", "coding", "chinese", "english", "retrieval", "verification"])
def test_fastest_verified_local_model_handles_routine_capabilities(capability):
    route = select_capability_route(profiles(), capability=capability, classification="LOCAL_ONLY")
    assert route.state == "READY"
    assert route.backend.model == "gemma3:1b"
    assert route.grants_execution_authority is False


def test_tool_selection_uses_only_model_that_passed_measured_gate():
    route = select_capability_route(profiles(), capability="tool_selection", classification="LOCAL_ONLY")
    assert route.state == "READY"
    assert route.backend.model == "gemma3:4b"


def test_strict_json_fails_into_deterministic_verification_instead_of_guessing():
    route = select_capability_route(profiles(), capability="structured_output", classification="LOCAL_ONLY")
    assert route.state == "VERIFY_REQUIRED"
    assert route.backend is None
    assert route.grants_execution_authority is False


def test_preferred_model_loss_falls_back_only_to_another_verified_model():
    current = profiles()
    unavailable_fast = tuple(
        CapabilityBackend(item.name, item.model, item.location, item.median_latency_seconds, item.verified_capabilities, available=item.model != "gemma3:1b")
        for item in current
    )
    route = select_capability_route(unavailable_fast, capability="chinese", classification="LOCAL_ONLY")
    assert route.state == "READY"
    assert route.backend.model == "gemma3:4b"


def test_pressure_queues_verified_local_work_without_cloud_fallback():
    route = select_capability_route(profiles(), capability="coding", classification="CLOUD_PERMITTED", local_saturated=True)
    assert route.state == "QUEUED"
    assert route.backend.location == "local"


def test_unverified_capability_and_unknown_classification_fail_closed():
    assert select_capability_route(profiles(), capability="vision", classification="SENSITIVE").state == "UNAVAILABLE"
    assert select_capability_route(profiles(), capability="reasoning", classification="UNKNOWN").state == "DENIED"


def test_profile_loader_rejects_cloud_overlap_and_unmeasured_latency(tmp_path):
    base = {
        "schema_version": "1.0",
        "privacy": "LOCAL_ONLY",
        "profiles": [{"name": "bad", "model": "bad", "location": "cloud", "median_latency_seconds": 0, "verified_capabilities": ["reasoning"], "failed_capabilities": ["reasoning"]}],
    }
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps(base), encoding="utf-8")
    with pytest.raises(ValueError):
        load_capability_profiles(path)


@pytest.mark.parametrize("latency", [float("nan"), float("inf"), float("-inf"), True, False, 0, -1, "0.1", None, 10**400])
def test_profile_loader_rejects_invalid_latency_evidence(tmp_path, latency):
    profile = {
        "schema_version": "1.0",
        "privacy": "LOCAL_ONLY",
        "profiles": [{
            "name": "local",
            "model": "candidate",
            "location": "local",
            "median_latency_seconds": latency,
            "verified_capabilities": ["reasoning"],
        }],
    }
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps(profile), encoding="utf-8")
    with pytest.raises(ValueError, match="finite measured positive latency|Non-finite JSON constant"):
        load_capability_profiles(path)


@pytest.mark.parametrize("latency", [float("nan"), float("inf"), float("-inf"), True, 0, -1, "0.1", None, 10**400])
def test_router_excludes_invalid_latency_without_cloud_fallback(latency):
    good = CapabilityBackend("good", "verified", "local", 2.0, frozenset({"reasoning"}))
    bad = CapabilityBackend("bad", "unmeasured", "local", latency, frozenset({"reasoning"}))
    cloud = CapabilityBackend("cloud", "remote", "cloud", 0.1, frozenset({"reasoning"}))
    route = select_capability_route((bad, good, cloud), capability="reasoning", classification="LOCAL_ONLY")
    assert route.state == "READY"
    assert route.backend == good
    assert route.grants_execution_authority is False
    missing = select_capability_route((bad, cloud), capability="reasoning", classification="CLOUD_PERMITTED")
    assert missing.state == "UNAVAILABLE"
    assert missing.backend is None


@pytest.mark.parametrize("configured,observed,deep,expected", [
    (("gemma3:1b","gemma3:4b"), ("gemma3:1b","gemma3:4b"), False, "gemma3:1b"),
    (("gemma3:1b","gemma3:4b"), ("gemma3:4b",), False, "gemma3:4b"),
    (("gemma3:1b","gemma3:12b"), ("gemma3:1b","gemma3:12b"), True, None),
    (("gemma3:1b","gemma3:12b"), ("gemma3:4b",), False, None),
    (("gemma3:1b","gemma3:4b"), ("gemma3:1b","gemma3:4b"), True, "gemma3:4b"),
])
def test_gateway_candidate_respects_runtime_roles_and_observed_tags(configured, observed, deep, expected):
    from types import SimpleNamespace
    from app.model_gateway import ModelGateway
    gateway = ModelGateway.__new__(ModelGateway)
    gateway.local_fast, gateway.local_deep = configured
    gateway.settings = SimpleNamespace(ollama_readiness=lambda: {"installed_models": list(observed), "error": None})
    gateway.local = lambda **kwargs: pytest.fail("assessment must not call inference")
    gateway.frontier = gateway.local
    route = gateway.plan_local_capability(capability="coding", classification="LOCAL_ONLY", deep_required=deep)
    assert route["state"] == ("READY" if expected else "UNAVAILABLE")
    assert (route["backend"]["model"] if route["backend"] else None) == expected
    assert route["assessment_only"] is True
    assert route["current_model_digest_verified"] is False
    assert route["grants_execution_authority"] is False
    json.dumps(route)


def test_runtime_readiness_failure_cannot_admit_historical_profile():
    from types import SimpleNamespace
    from app.model_gateway import ModelGateway
    gateway = ModelGateway.__new__(ModelGateway)
    gateway.local_fast, gateway.local_deep = "gemma3:1b", "gemma3:4b"
    gateway.settings = SimpleNamespace(ollama_readiness=lambda: {"installed_models": ["gemma3:1b"], "error": "TimeoutError"})
    route = gateway.plan_local_capability(capability="coding", classification="LOCAL_ONLY")
    assert route["state"] == "UNAVAILABLE"
    assert route["runtime_observation_error"] == "TimeoutError"


def test_runtime_candidate_never_selects_unqualified_or_unobserved_model():
    from app.capability_router import select_runtime_capability_candidate
    route = select_runtime_capability_candidate(
        profiles(), capability="tool_selection", classification="LOCAL_ONLY",
        configured_models=("gemma3:1b",), observed_models=("gemma3:1b","gemma3:4b"),
    )
    assert route.state == "UNAVAILABLE"
    assert route.backend is None


def test_capability_selection_preserves_stable_rank_and_local_boundary():
    first = CapabilityBackend("same", "first", "local", 1.0, frozenset({"coding"}))
    second = CapabilityBackend("same", "second", "local", 1.0, frozenset({"coding"}))
    faster_cloud = CapabilityBackend("cloud", "remote", "cloud", 0.1, frozenset({"coding"}))
    unavailable = CapabilityBackend("a", "off", "local", 0.1, frozenset({"coding"}), False)
    slower = CapabilityBackend("a", "slow", "local", 2.0, frozenset({"coding"}))
    for saturated in (False, True):
        route = select_capability_route((slower, faster_cloud, unavailable, first, second),
                                        capability="coding", classification="CLOUD_PERMITTED",
                                        local_saturated=saturated)
        assert route.backend is first
        assert route.state == ("QUEUED" if saturated else "READY")
        assert not route.grants_execution_authority


@pytest.mark.parametrize("override", [
    {"name": 7}, {"name": " local "}, {"model": True}, {"model": ""},
    {"verified_capabilities": "coding"}, {"verified_capabilities": {"coding": True}},
    {"verified_capabilities": [7]}, {"verified_capabilities": ["coding", 7]},
    {"verified_capabilities": ["coding", "coding"]}, {"verified_capabilities": ["Coding"]},
    {"verified_capabilities": [" coding"]}, {"verified_capabilities": []},
    {"failed_capabilities": "coding"}, {"failed_capabilities": [None]},
    {"failed_capabilities": ["coding"]}, {"failed_capabilities": ["reasoning", "reasoning"]},
])
def test_profile_loader_does_not_coerce_qualification_evidence(tmp_path, override):
    row = {"name": "local", "model": "candidate", "location": "local",
           "median_latency_seconds": 1, "verified_capabilities": ["coding"],
           "failed_capabilities": []}
    row.update(override)
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps({"schema_version": "1.0", "privacy": "LOCAL_ONLY",
                               "profiles": [row]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_capability_profiles(path)


@pytest.mark.parametrize("rows", [None, {}, "profile", [], [None], [1]])
def test_profile_loader_rejects_invalid_profile_container(tmp_path, rows):
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps({"schema_version": "1.0", "privacy": "LOCAL_ONLY",
                               "profiles": rows}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_capability_profiles(path)


def test_duplicate_key_cannot_erase_failed_capability_evidence(tmp_path):
    raw = ('{"schema_version":"1.0","privacy":"LOCAL_ONLY","profiles":['
           '{"name":"local","model":"candidate","location":"local","median_latency_seconds":1,'
           '"verified_capabilities":["coding"],"failed_capabilities":["coding"],'
           '"failed_capabilities":[]}]}')
    path = tmp_path / "profiles.json"
    path.write_text(raw, encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate JSON key"):
        load_capability_profiles(path)


@pytest.mark.parametrize("backend", [
    CapabilityBackend("local", "candidate", "local", .1, "not_coding"),
    CapabilityBackend("local", "candidate", "local", .1, frozenset({"coding"}), available="false"),
    CapabilityBackend("local", "candidate", "local", .1, frozenset({"coding"}), available=1),
    CapabilityBackend(7, "candidate", "local", .1, frozenset({"coding"})),
    CapabilityBackend("local", " ", "local", .1, frozenset({"coding"})),
    CapabilityBackend("local", "candidate", "local", .1, frozenset({"coding", 7})),
    None,
])
def test_invalid_in_memory_evidence_cannot_outrank_qualified_backend(backend):
    from app.capability_router import select_runtime_capability_candidate
    qualified = CapabilityBackend("good", "verified", "local", 2.0, frozenset({"coding"}))
    for route in (
        select_capability_route((backend, qualified), capability="coding", classification="LOCAL_ONLY"),
        select_runtime_capability_candidate(
            (backend, qualified), capability="coding", classification="LOCAL_ONLY",
            configured_models=("candidate", "verified"), observed_models=("candidate", "verified")),
    ):
        assert route.state == "READY"
        assert route.backend is qualified
        assert not route.grants_execution_authority
    rejected = select_capability_route((backend,), capability="coding", classification="LOCAL_ONLY")
    assert rejected.state == "UNAVAILABLE"
    assert rejected.backend is None


@pytest.mark.parametrize("kwargs", [
    {"capability": None}, {"capability": 1}, {"classification": []},
    {"classification": True}, {"local_saturated": "false"}, {"local_saturated": 1},
])
def test_invalid_selection_metadata_is_denied(kwargs):
    arguments = {"capability": "coding", "classification": "LOCAL_ONLY"}
    arguments.update(kwargs)
    route = select_capability_route(profiles(), **arguments)
    assert route.state == "DENIED"
    assert route.backend is None
    assert not route.grants_execution_authority


@pytest.mark.parametrize("root", [None, [], 0, "bad"])
def test_profile_loader_rejects_non_object_root(tmp_path, root):
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps(root), encoding="utf-8")
    with pytest.raises(ValueError):
        load_capability_profiles(path)


def test_profile_loader_enforces_existing_strict_json_byte_budget(tmp_path):
    path = tmp_path / "profiles.json"
    path.write_text(" " * 2_000_001, encoding="utf-8")
    with pytest.raises(ValueError, match="Bounded text required"):
        load_capability_profiles(path)


def test_profile_loader_rejects_duplicate_model_identity(tmp_path):
    row = {"name": "local", "model": "candidate", "location": "local",
           "median_latency_seconds": 1, "verified_capabilities": ["coding"]}
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps({"schema_version": "1.0", "privacy": "LOCAL_ONLY",
                               "profiles": [row, row]}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_capability_profiles(path)


@pytest.mark.parametrize("conflict", [
    {},
    {"available": False},
    {"verified_capabilities": frozenset({"reasoning"})},
    {"median_latency_seconds": 9.0},
    {"location": "cloud"},
    {"verified_capabilities": "coding"},
])
@pytest.mark.parametrize("saturated", [False, True])
@pytest.mark.parametrize("with_fallback", [False, True])
def test_duplicate_runtime_evidence_identity_abstains_or_selects_unrelated_fallback(
        conflict, saturated, with_fallback):
    from dataclasses import replace
    from itertools import permutations
    from app.capability_router import select_runtime_capability_candidate

    original = CapabilityBackend("fast", "fast:1", "local", 0.1, frozenset({"coding"}))
    contradictory = replace(original, **conflict)
    fallback = CapabilityBackend("safe", "safe:1", "local", 2.0, frozenset({"coding"}))
    rows = (original, contradictory, fallback) if with_fallback else (original, contradictory)
    expected = fallback if with_fallback else None
    state = ("QUEUED" if saturated else "READY") if with_fallback else "UNAVAILABLE"
    for ordered in permutations(rows):
        direct = select_capability_route(ordered, capability="coding", classification="LOCAL_ONLY",
                                         local_saturated=saturated)
        runtime = select_runtime_capability_candidate(
            ordered, capability="coding", classification="LOCAL_ONLY",
            configured_models=("fast:1", "safe:1"), observed_models=("fast:1", "safe:1"),
            local_saturated=saturated,
        )
        for route in (direct, runtime):
            assert route.state == state
            assert route.backend == expected
            assert route.grants_execution_authority is False


@pytest.mark.parametrize("model", [" ", " gemma3:1b", "gemma3:1b ", "gemma3:1b\n"])
def test_runtime_candidate_rejects_noncanonical_model_identity(model):
    from app.capability_router import select_runtime_capability_candidate

    for configured, observed in (((model,), ("gemma3:1b",)), (("gemma3:1b",), (model,))):
        route = select_runtime_capability_candidate(
            profiles(), capability="coding", classification="LOCAL_ONLY",
            configured_models=configured, observed_models=observed,
        )
        assert route.state == "DENIED"
        assert route.backend is None


@pytest.mark.parametrize("available", [False, "false", "true", 1, 0, None, []])
def test_profile_availability_cannot_be_ignored_or_coerced(tmp_path, available):
    row = {"name": "local", "model": "candidate", "location": "local",
           "median_latency_seconds": 1, "verified_capabilities": ["coding"],
           "available": available}
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps({"schema_version": "1.0", "privacy": "LOCAL_ONLY",
                               "profiles": [row]}), encoding="utf-8")
    if available is False:
        backends = load_capability_profiles(path)
        assert backends[0].available is False
        assert select_capability_route(backends, capability="coding",
                                       classification="LOCAL_ONLY").state == "UNAVAILABLE"
    else:
        with pytest.raises(ValueError, match="availability must be boolean"):
            load_capability_profiles(path)
