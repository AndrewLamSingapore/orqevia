"""Off-host, read-only estate observation; not a release or runtime authority."""

from datetime import datetime, timezone
import re

from scripts import portfolio_release_github_evidence as github
from scripts import portfolio_release_vercel_evidence as vercel
from scripts.portfolio_release_github_evidence import EvidenceUnavailable

_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_PROJECT = re.compile(r"prj_[A-Za-z0-9]+")
_SHA = re.compile(r"[0-9a-f]{40}")
_MAX_REPOSITORIES = 20


def _stamp():
    return datetime.now(timezone.utc).isoformat()


def collect(github_token, vercel_token, *, owner, team, inventory):
    """Observe each expected repository once using the existing provider readers.

    No provider mutations, retries, credentials in output, or automatic execution.
    Inventory must be an explicitly configured repo-to-project-ID mapping.
    Each observation retains its source timestamp. Missing coverage never passes.
    """
    if (
        not isinstance(owner, str)
        or not re.fullmatch(r"[A-Za-z0-9_.-]+", owner)
        or not isinstance(inventory, dict)
        or not 0 < len(inventory) <= _MAX_REPOSITORIES
        or any(not isinstance(k, str) or not _REPO.fullmatch(k) or k.split("/")[0] != owner for k in inventory)
        or len({k.casefold() for k in inventory}) != len(inventory)
        or any(v is not None and (not isinstance(v, str) or not _PROJECT.fullmatch(v)) for v in inventory.values())
    ):
        raise ValueError("invalid estate inventory")
    targets = [v for v in inventory.values() if v is not None]
    if len(targets) != len(set(targets)):
        raise ValueError("duplicate project identity")
    started = _stamp()
    reasons = []
    visible_repos = None
    visible_projects = None
    try:
        result = github.discover(github_token, owner)
        visible_repos = {r["repository"]: r for r in result["repositories"]}
        if set(visible_repos) != set(inventory):
            reasons.append("github_inventory_mismatch")
    except EvidenceUnavailable:
        reasons.append("github_inventory_unavailable")
    try:
        result = vercel.discover_projects(vercel_token, team)
        visible_projects = set(result["projects"])
        if visible_projects != set(targets):
            reasons.append("vercel_inventory_mismatch")
    except EvidenceUnavailable:
        reasons.append("vercel_inventory_unavailable")
    rows = []
    for repo, project in sorted(inventory.items()):
        row = {
            "repository": repo,
            "project": project,
            "source_sha": None,
            "source_observed_at": None,
            "required_checks_observed": None,
            "deployment": None,
            "deployed_source_sha": None,
            "deployment_observed_at": None,
            "alignment": "UNAVAILABLE",
            "runtime_status": "UNVERIFIED",
            "reasons": [],
        }
        if visible_repos is None or repo not in visible_repos:
            row["reasons"].append("repository_not_observed")
        elif visible_repos[repo]["archived"]:
            row["reasons"].append("repository_archived")
        else:
            branch = visible_repos[repo]["default_branch"]
            row["branch"] = branch
            try:
                source = github.observe_branch(github_token, repo, branch)
                if (
                    source.get("repository") != repo
                    or source.get("branch") != branch
                    or not isinstance(source.get("source_sha"), str)
                    or not _SHA.fullmatch(source["source_sha"])
                    or "branch_or_policy_changed_during_read" in source.get("reasons", [])
                ):
                    raise EvidenceUnavailable("source identity or stability unverified")
                row.update(
                    source_sha=source["source_sha"],
                    source_observed_at=source["observed_at"],
                    required_checks_observed=source["required_checks_observed"] is True,
                )
                if not row["required_checks_observed"]:
                    row["reasons"].append("required_checks_unverified")
            except EvidenceUnavailable:
                row["reasons"].append("branch_evidence_unavailable")
        if project is None:
            row["alignment"] = "NO_MAPPED_VERCEL_TARGET"
        elif visible_projects is None or project not in visible_projects:
            row["reasons"].append("project_not_observed")
        else:
            try:
                deployed = vercel.observe_production(vercel_token, team, project, repo)
                if (
                    deployed.get("repository") != repo
                    or deployed.get("project") != project
                    or not isinstance(deployed.get("source_sha"), str)
                    or not _SHA.fullmatch(deployed["source_sha"])
                ):
                    raise EvidenceUnavailable("deployment identity unverified")
                row.update(
                    deployment=deployed["deployment"],
                    deployed_source_sha=deployed["source_sha"],
                    deployment_observed_at=deployed["observed_at"],
                )
                if row["source_sha"] is not None:
                    row["alignment"] = (
                        "MATCHED" if row["source_sha"] == row["deployed_source_sha"] else "DIFFERENT_REVISIONS"
                    )
            except EvidenceUnavailable:
                row["reasons"].append("production_pointer_evidence_unavailable")
        rows.append(row)
    return {
        "schema": "orqevia.estate-cloud-observation.v1",
        "started_at": started,
        "completed_at": _stamp(),
        "collection_status": "PARTIAL" if reasons or any(r["reasons"] for r in rows) else "OBSERVED",
        "inventory_match": None if visible_repos is None or visible_projects is None else not reasons,
        "coverage_certified": False,
        "runtime_verified": False,
        "publication_authorized": False,
        "execution_authorized": False,
        "reasons": reasons,
        "repositories": rows,
        "limitations": [
            "sequential observations, not an atomic estate snapshot",
            "no public alias, artifact digest, billing or health verification",
            "unmapped targets require independent qualification",
        ],
    }


def main(argv=None):
    """Explicit operator invocation. Credentials come only from process environment."""
    import argparse
    import json
    import os
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", required=True)
    parser.add_argument("--team", required=True)
    parser.add_argument(
        "--inventory", required=True, type=Path, help="JSON object mapping full repository names to project IDs or null"
    )
    args = parser.parse_args(argv)
    try:
        with args.inventory.open("rb") as handle:
            raw = handle.read(65537)
        if len(raw) > 65536:
            raise ValueError("inventory file exceeds bound")

        def unique_pairs(pairs):
            value = {}
            for key, item in pairs:
                if key in value:
                    raise ValueError("duplicate inventory key")
                value[key] = item
            return value

        inventory = json.loads(raw, object_pairs_hook=unique_pairs)
        github_token = os.environ.get("ORQEVIA_ESTATE_GITHUB_READ_TOKEN")
        vercel_token = os.environ.get("ORQEVIA_ESTATE_VERCEL_READ_TOKEN")
        if not github_token or not vercel_token:
            raise ValueError("read credentials unavailable")
        report = collect(github_token, vercel_token, owner=args.owner, team=args.team, inventory=inventory)
    except (ValueError, OSError, EvidenceUnavailable):
        parser.exit(2, "Estate observation unavailable: check inventory and read-only credentials.\n")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["collection_status"] == "OBSERVED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
