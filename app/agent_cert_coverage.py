"""Read-only inventory of certification challenge and oracle coverage.

A source-owned challenge is not proof that a worker ran, a reviewer accepted
an artifact, or a capability earned an L7 level. This report never dispatches
jobs, calls models, signs records, or reads private evidence manifests.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from .agent_cert_a19_baseline import SUPPORTED_CASES as A19_BASELINE
from .agent_cert_a19_cases import SUPPORTED_CASES as A19_QUALITY
from .agent_cert_a19_general import SUPPORTED_CASES as A19_GENERAL
from .agent_cert_artifact_events import SUPPORTED_CASES as A19_ARTIFACT
from .agent_cert_authority_events import SUPPORTED_CASES as A19_AUTHORITY
from .agent_cert_cases import case_ids
from .agent_cert_role_review import canonical_case_spec
from .agent_registry import load_agent_registry


def _expected_kind(agent_id: str, capability: str, case_id: str) -> str:
    if case_id == "role:normal":
        return "exact_synthetic_oracle"
    if case_id == "baseline:initialization":
        return "original_runtime_event"
    if (agent_id, capability) == ("a19", "responsibility.a19"):
        if case_id in ("baseline:identity", *A19_ARTIFACT, *A19_AUTHORITY):
            return "original_runtime_event"
        if case_id in (*A19_BASELINE, *A19_GENERAL, *A19_QUALITY):
            return "exact_synthetic_oracle"
    return "additional_qualification_required"


def _source_status(agent_id: str, capability: str, case_id: str) -> str:
    expected = _expected_kind(agent_id, capability, case_id)
    if expected == "additional_qualification_required":
        return expected
    try:
        spec = canonical_case_spec(agent_id, capability, case_id)
        request = spec["request"]
        # Original event adapters use a numeric zero cost, not necessarily int.
        # Their independent review is bound by their owning event contract.
        cost = request["max_cost_usd"]
        review = spec.get("independent_review")
        if expected == "original_runtime_event":
            cost_ok = type(cost) in (int, float) and cost == 0
            if case_id in A19_AUTHORITY:
                review = (
                    spec.get("oracle_id") == "a19.original-authority-read-events.v1"
                    and request.get("deterministic_operation") == "certification_authority_event"
                    and spec.get("evidence_scope")
                    == "ACTUAL_REGISTERED_AUTHORITY_READ_AND_PUBLIC_SYNTHETIC_ASSESSMENT_ONLY"
                    and spec.get("consequential_guard_denial_proven") is False
                )
        else:
            cost_ok = type(cost) is int and cost == 0
        if (
            spec["agent_id"] != agent_id
            or spec["capability_id"] != capability
            or spec["case"] != case_id
            or spec["certification"] != "UNVERIFIED"
            or request["data_classification"] != "LOCAL_ONLY"
            or not cost_ok
            or not review
        ):
            return "source_contract_invalid"
    except (KeyError, TypeError, ValueError, RuntimeError):
        return "source_contract_invalid"
    return expected


def certification_coverage() -> dict[str, Any]:
    """Compute source coverage over every current responsibility and L7 case."""
    registry = load_agent_registry()
    required = case_ids()
    totals: Counter[str] = Counter()
    rows = []
    for agent in registry["agents"]:
        agent_id = agent["id"]
        for capability in agent["capability_requirements"]:
            cases: dict[str, list[str]] = {}
            for case_id in required:
                status = _source_status(agent_id, capability, case_id)
                cases.setdefault(status, []).append(case_id)
                totals[status] += 1
            rows.append(
                {
                    "agent_id": agent_id,
                    "capability_id": capability,
                    "source_coverage": {key: len(values) for key, values in sorted(cases.items())},
                    "cases": cases,
                }
            )
    return {
        "schema": "collective_certification_source_coverage.v1",
        "registry_version": registry["registry_version"],
        "agent_count": len(registry["agents"]),
        "responsibility_count": len(rows),
        "required_cases_per_responsibility": len(required),
        "required_case_slots": len(rows) * len(required),
        "source_coverage": dict(sorted(totals.items())),
        "runtime_execution_verified": False,
        "independent_attestation_verified": False,
        "certification_status": "NOT_ASSESSED",
        "grants_authority": False,
        "rows": rows,
    }
