"""Read-only publication preflight; deliberately no mutation authority."""

from datetime import datetime, timezone

from scripts import portfolio_release_github_evidence as github
from scripts import portfolio_release_vercel_evidence as vercel
from scripts.portfolio_release_github_evidence import EvidenceUnavailable


def preflight(github_token, vercel_token, *, owner, team, inventory, repository, branch="main"):
    """Join live provider reads, reporting explicit holds rather than guessing.

    Inventory is a caller-supplied expected mapping of repository to project ID
    or None. The adapters cannot certify full visibility, receipt provenance,
    release inputs or quotas. Even successful observations cannot grant release.
    """
    reasons = {
        "inventory_coverage_uncertified",
        "review_build_security_functional_evidence_unverified",
        "artifact_digest_unverified",
        "quota_and_cost_unverified",
        "public_alias_unverified",
        "publication_authority_unavailable",
    }
    source = None
    deployed = None
    deployment = None
    if not isinstance(inventory, dict) or not inventory or repository not in inventory:
        reasons.add("expected_inventory_invalid")
        project = None
    else:
        project = inventory[repository]
        targets = [value for value in inventory.values() if value is not None]
        if any(not isinstance(value, str) or not value for value in targets):
            reasons.add("expected_project_identity_invalid")
        elif len(targets) != len(set(targets)):
            reasons.add("expected_project_identity_duplicate")
        try:
            observed = github.discover(github_token, owner)
            names = {row["repository"] for row in observed["repositories"]}
            if names != set(inventory):
                reasons.add("github_inventory_mismatch")
        except EvidenceUnavailable:
            reasons.add("github_inventory_unavailable")
        try:
            observed = vercel.discover_projects(vercel_token, team)
            if set(observed["projects"]) != set(value for value in targets if isinstance(value, str)):
                reasons.add("vercel_inventory_mismatch")
        except EvidenceUnavailable:
            reasons.add("vercel_inventory_unavailable")
    if project is None:
        reasons.add("target_unqualified")
    else:
        try:
            evidence = github.observe_branch(github_token, repository, branch)
            source = evidence["source_sha"]
            if not evidence["required_checks_observed"]:
                reasons.add("required_github_checks_unverified")
                reasons.update(evidence["reasons"])
        except EvidenceUnavailable:
            reasons.add("github_branch_evidence_unavailable")
        try:
            evidence = vercel.observe_production(vercel_token, team, project, repository)
            deployed = evidence["source_sha"]
            deployment = evidence["deployment"]
        except EvidenceUnavailable:
            reasons.add("vercel_production_evidence_unavailable")
        if source is not None and deployed is not None and source == deployed:
            reasons.add("same_source_not_proof_of_identical_artifact")
    return {
        "decision": "HOLD",
        "repository": repository,
        "branch": branch,
        "source_sha": source,
        "deployed_source_sha": deployed,
        "deployment": deployment,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "reasons": sorted(reasons),
        "publication_authorized": False,
        "quota_reserved": False,
    }
