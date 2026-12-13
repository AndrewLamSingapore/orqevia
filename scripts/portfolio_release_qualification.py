"""Read-only portfolio release evidence evaluator (PRI-002 reference).

Inputs are normalized observations, NOT authenticated by this module.
A positive result is review-ready only, never permission to deploy.
"""

from datetime import datetime, timezone
import hashlib
import json
import re

SHA = re.compile(r"[0-9a-f]{40}")
DIGEST = re.compile(r"[0-9a-f]{64}")
NAME = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
POLICY = "pri-002-reference-v3"
GATES = ("review", "build", "security", "functional", "public_claims", "assessment", "canary", "recovery")


def _valid(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _fresh(value, now, max_age):
    if not isinstance(value, str):
        return False
    try:
        observed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        age = (now - observed).total_seconds()
        return 0 <= age <= max_age
    except (ValueError, TypeError, OverflowError):
        return False


def evaluate(inventory, observed, candidate, *, now, max_age=900, required_checks_by_repository=None):
    """Return a deterministic unsigned receipt, fail closed on missing inputs.

    inventory: trusted expected repository->target mapping (None: non-Vercel).
    observed: independently discovered repository->target mapping.
    candidate: normalized evidence for one repository and immutable source.
    required_checks_by_repository: separate caller-supplied reviewed policy.
    Caller must separately authenticate policy/provenance and authorize mutations.
    """
    if not isinstance(now, datetime) or now.tzinfo is None or type(max_age) is not int or not 0 < max_age <= 3600:
        raise ValueError("explicit timezone-aware clock and bounded age required")
    reasons = []
    if (
        not isinstance(inventory, dict)
        or not inventory
        or not isinstance(observed, dict)
        or inventory != observed
        or any(
            not _valid(NAME, name) or (target is not None and (not isinstance(target, str) or not target))
            for name, target in inventory.items()
        )
    ):
        reasons.append("inventory_mismatch")
    elif len([v for v in inventory.values() if v is not None]) != len({v for v in inventory.values() if v is not None}):
        reasons.append("duplicate_target")
    if not isinstance(candidate, dict):
        candidate = {}
    repository = candidate.get("repository")
    source = candidate.get("source_sha")
    artifact = candidate.get("artifact_sha256")
    if (
        not _valid(NAME, repository)
        or not isinstance(inventory, dict)
        or repository not in inventory
        or inventory[repository] is None
        or candidate.get("target") != inventory[repository]
    ):
        reasons.append("target_unqualified")
    if not _valid(SHA, source):
        reasons.append("source_unqualified")
    if not _valid(DIGEST, artifact):
        reasons.append("artifact_unqualified")
    if not _fresh(candidate.get("observed_at"), now, max_age):
        reasons.append("stale_candidate")
    required = candidate.get("required_checks")
    expected = (required_checks_by_repository.get(repository)
                if isinstance(required_checks_by_repository, dict) and isinstance(repository, str) else None)
    if (not isinstance(expected, (list, tuple)) or not expected
            or any(not isinstance(name, str) or not name for name in expected)
            or len(set(expected)) != len(expected)
            or not isinstance(required, list)
            or any(not isinstance(name, str) for name in required)
            or set(required) != set(expected)):
        reasons.append("required_check_policy_unqualified")
    checks = candidate.get("checks")
    if (
        not isinstance(required, list)
        or not required
        or any(not isinstance(name, str) or not name for name in required)
        or len(set(required)) != len(required)
        or not isinstance(checks, dict)
        or set(checks) != set(required)
    ):
        reasons.append("check_inventory_unqualified")
    else:
        for name in required:
            check = checks[name]
            if (
                not isinstance(check, dict)
                or check.get("source_sha") != source
                or check.get("conclusion") != "success"
                or not _fresh(check.get("completed_at"), now, max_age)
                or not _fresh(check.get("observed_at"), now, max_age)
                or not _fresh(check.get("completed_at"), datetime.fromisoformat(check["observed_at"].replace("Z", "+00:00")), max_age)
            ):
                reasons.append("required_check_unqualified")
                break
    for gate in GATES:
        evidence = candidate.get(gate)
        if (
            not isinstance(evidence, dict)
            or evidence.get("source_sha") != source
            or evidence.get("result") != "pass"
            or not _valid(DIGEST, evidence.get("evidence_sha256"))
            or not _fresh(evidence.get("observed_at"), now, max_age)
        ):
            reasons.append(gate + "_unqualified")
        elif gate in ("canary", "recovery") and (
            evidence.get("artifact_sha256") != artifact
            or evidence.get("environment") != "isolated"
            or (gate == "recovery" and (
                not _valid(DIGEST, evidence.get("recovery_artifact_sha256"))
                or evidence.get("recovery_artifact_sha256") != candidate.get("deployed_artifact_sha256")
                or evidence.get("data_compatible") is not True
            ))
        ):
            reasons.append(gate + "_binding_unqualified")
    quota = candidate.get("quota")
    if (
        not isinstance(quota, dict)
        or quota.get("target") != candidate.get("target")
        or type(quota.get("remaining")) is not int
        or quota["remaining"] <= 0
        or type(quota.get("incremental_cost_minor")) is not int
        or quota["incremental_cost_minor"] != 0
        or quota.get("restricted") is not False
        or not _fresh(quota.get("observed_at"), now, max_age)
    ):
        reasons.append("quota_unqualified")
    deployed = candidate.get("deployed_artifact_sha256")
    if not _valid(DIGEST, deployed):
        reasons.append("deployed_artifact_unknown")
    if reasons:
        decision = "HOLD"
    elif artifact == deployed:
        decision = "NO_DEPLOY_IDENTICAL_ARTIFACT"
    else:
        decision = "REVIEW_READY"
    # Hash only validated decision inputs, never raw provider logs or secrets.
    # A digest binds content but does not authenticate its origin.
    evidence_binding = None
    if not reasons:
        binding = {
            "inventory": inventory,
            "target": candidate["target"],
            "candidate_observed_at": candidate["observed_at"],
            "max_age": max_age,
            "required_checks": sorted(expected),
            "checks": {
                name: {key: checks[name][key] for key in ("source_sha", "conclusion", "completed_at", "observed_at")}
                for name in sorted(required)
            },
            "gates": {
                gate: {key: candidate[gate][key] for key in ("source_sha", "result", "evidence_sha256", "observed_at")}
                for gate in GATES
            },
            "canary_environment": candidate["canary"]["environment"],
            "recovery_environment": candidate["recovery"]["environment"],
            "recovery_artifact_sha256": candidate["recovery"]["recovery_artifact_sha256"],
            "data_compatible": candidate["recovery"]["data_compatible"],
            "quota": {key: quota[key] for key in ("target", "remaining", "incremental_cost_minor", "restricted", "observed_at")},
            "deployed_artifact_sha256": deployed,
        }
        evidence_binding = hashlib.sha256(json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    receipt = {
        "policy": POLICY,
        "decision": decision,
        "reasons": sorted(set(reasons)),
        "repository": repository if _valid(NAME, repository) else None,
        "source_sha": source if _valid(SHA, source) else None,
        "artifact_sha256": artifact if _valid(DIGEST, artifact) else None,
        "evaluated_at": now.astimezone(timezone.utc).isoformat(),
        "provenance": "UNAUTHENTICATED_NORMALIZED_INPUT",
        "publication_authorized": False,
        "evidence_binding_sha256": evidence_binding,
    }
    encoded = json.dumps(receipt, sort_keys=True, separators=(",", ":")).encode()
    receipt["receipt_sha256"] = hashlib.sha256(encoded).hexdigest()
    return receipt
