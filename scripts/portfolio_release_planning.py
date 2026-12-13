"""PRI-003: deterministic, non-mutating release planning reference.

No queue reservation, trusted provenance, provider calls or publication authority.
"""

from scripts.portfolio_release_qualification import evaluate


def plan(inventory, observed, candidates, *, now, max_age=900, required_checks_by_repository=None):
    """Select at most one review candidate; never dispatch or reserve quota.

    Input ordering does not affect selection. Conflicting source/artifact
    candidates for the same target hold that target rather than guessing which
    commit is newer. Target quota is not assumed to be independent.
    """
    if not isinstance(candidates, list) or len(candidates) > 100:
        raise ValueError("bounded candidate list required")
    receipts = [
        evaluate(inventory, observed, candidate, now=now, max_age=max_age,
                 required_checks_by_repository=required_checks_by_repository)
        for candidate in candidates
    ]
    # Include raw target only from a valid inventory mapping, not caller metadata.
    groups = {}
    held = []
    for receipt in receipts:
        repo = receipt["repository"]
        if receipt["decision"] != "REVIEW_READY" and receipt["decision"] != "NO_DEPLOY_IDENTICAL_ARTIFACT":
            held.append(receipt)
        else:
            groups.setdefault(repo, []).append(receipt)
    ready = []
    identical = []
    conflicts = []
    for repo, rows in sorted(groups.items()):
        if any(row["repository"] == repo for row in held):
            conflicts.append(repo)
            continue
        identities = {(row["source_sha"], row["artifact_sha256"], row["decision"], row["receipt_sha256"]) for row in rows}
        if len(identities) != 1:
            conflicts.append(repo)
            continue
        row = rows[0]
        if row["decision"] == "NO_DEPLOY_IDENTICAL_ARTIFACT":
            identical.append(row)
        else:
            ready.append(row)
    # Conservative reference: global serialization, no priority claims from
    # untrusted callers. A future queue must persist locks and revalidate.
    ready.sort(key=lambda row: (row["repository"], row["source_sha"]))
    held.sort(key=lambda row: row["receipt_sha256"])
    return {
        "policy": "pri-003-planning-reference-v1",
        "decision": "REVIEW_ONE" if ready else "HOLD_OR_NO_CHANGE",
        "review_candidate": ready[0] if ready else None,
        "deferred": ready[1:],
        "identical": identical,
        "held": held,
        "conflicting_repositories": conflicts,
        "publication_authorized": False,
        "quota_reserved": False,
        "provenance": "UNAUTHENTICATED_NORMALIZED_INPUT",
    }
