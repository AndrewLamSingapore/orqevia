"""Read-only GitHub evidence collection; never authorizes publication."""

from datetime import datetime, timezone
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

_NAME = re.compile(r"[A-Za-z0-9_.-]+")
_SHA = re.compile(r"[0-9a-f]{40}")
_MAX_PAGES = 20
_PAGE_SIZE = 100
_MAX_BODY = 8 * 1024 * 1024


class EvidenceUnavailable(RuntimeError):
    """A bounded read could not establish provider evidence."""


def decode_provider_json(body):
    """Reject ambiguous object keys and non-JSON numeric constants."""
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate provider response key")
            result[key] = value
        return result

    def invalid_constant(_value):
        raise ValueError("Invalid provider response constant")

    return json.loads(body, object_pairs_hook=pairs, parse_constant=invalid_constant)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get(token, path, params=None):
    if not isinstance(token, str) or not token or any(c.isspace() for c in token):
        raise EvidenceUnavailable("GitHub credential unavailable")
    url = "https://api.github.com" + path
    if params:
        url += "?" + urlencode(params)
    request = Request(
        url,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="GET",
    )
    try:
        with build_opener(_NoRedirect()).open(request, timeout=15) as response:
            body = response.read(_MAX_BODY + 1)
            if len(body) > _MAX_BODY:
                raise EvidenceUnavailable("GitHub response exceeds bound")
            return decode_provider_json(body)
    except (HTTPError, URLError, OSError, ValueError):
        raise EvidenceUnavailable("GitHub read unavailable") from None


def _pages(token, path, params, key=None):
    rows = []
    for page in range(1, _MAX_PAGES + 1):
        result = _get(token, path, {**params, "per_page": _PAGE_SIZE, "page": page})
        batch = result if key is None else result.get(key) if isinstance(result, dict) else None
        if not isinstance(batch, list) or len(batch) > _PAGE_SIZE or any(not isinstance(row, dict) for row in batch):
            raise EvidenceUnavailable("Malformed GitHub page")
        rows.extend(batch)
        if len(batch) < _PAGE_SIZE:
            return rows
    raise EvidenceUnavailable("GitHub pagination bound reached")


def discover(token, owner):
    """Collect visible owner repositories; token visibility is not proof of completeness."""
    if not isinstance(owner, str) or not _NAME.fullmatch(owner):
        raise EvidenceUnavailable("Invalid owner")
    rows = _pages(token, "/user/repos", {"affiliation": "owner", "sort": "full_name", "direction": "asc"})
    names = {}
    for row in rows:
        account = row.get("owner")
        name = row.get("name")
        if not isinstance(account, dict) or str(account.get("login", "")).casefold() != owner.casefold():
            raise EvidenceUnavailable("Unexpected repository owner")
        if not isinstance(name, str) or not _NAME.fullmatch(name) or type(row.get("archived")) is not bool:
            raise EvidenceUnavailable("Malformed repository identity")
        branch = row.get("default_branch")
        if not isinstance(branch, str) or not branch:
            raise EvidenceUnavailable("Missing default branch")
        identity = owner + "/" + name
        if identity.casefold() in names:
            raise EvidenceUnavailable("Duplicate repository identity")
        names[identity.casefold()] = {"repository": identity, "default_branch": branch, "archived": row["archived"]}
    return {
        "repositories": sorted(names.values(), key=lambda row: row["repository"].casefold()),
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "coverage_certified": False,
        "publication_authorized": False,
    }


def observe_branch(token, repository, branch, *, now=None, max_age=900):
    """Collect exact-head required-check observations; ambiguity remains a hold."""
    if not isinstance(repository, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
        raise EvidenceUnavailable("Invalid repository")
    if not isinstance(branch, str) or not branch or len(branch) > 255:
        raise EvidenceUnavailable("Invalid branch")
    if now is not None and (not isinstance(now, datetime) or now.utcoffset() is None):
        raise ValueError("timezone-aware observation clock required")
    if type(max_age) is not int or not 0 < max_age <= 3600:
        raise ValueError("bounded check age required")
    path = "/repos/" + repository
    branch_path = path + "/branches/" + quote(branch, safe="")
    before = _get(token, branch_path)
    if not isinstance(before, dict) or before.get("name") != branch:
        raise EvidenceUnavailable("Unexpected branch")
    commit = before.get("commit")
    sha = commit.get("sha") if isinstance(commit, dict) else None
    if not isinstance(sha, str) or not _SHA.fullmatch(sha):
        raise EvidenceUnavailable("Missing immutable head")
    protection = before.get("protection")
    required = protection.get("required_status_checks") if isinstance(protection, dict) else None
    configured = required.get("checks") if isinstance(required, dict) else None
    contexts = required.get("contexts") if isinstance(required, dict) else None
    reasons = []
    observations = []
    if before.get("protected") is not True or not isinstance(configured, list) or not configured:
        reasons.append("required_protection_unverified")
    else:
        runs = _pages(token, path + "/commits/" + sha + "/check-runs", {"filter": "all"}, "check_runs")
        seen = set()
        for check in configured:
            name = check.get("context") if isinstance(check, dict) else None
            app = check.get("app_id") if isinstance(check, dict) else None
            if not isinstance(name, str) or not name or type(app) is not int or app <= 0 or name in seen:
                reasons.append("required_check_identity_unverified")
                continue
            seen.add(name)
            matches = [
                run
                for run in runs
                if run.get("name") == name and isinstance(run.get("app"), dict)
                and type(run["app"].get("id")) is int and run["app"]["id"] == app
            ]
            if len(matches) != 1:
                reasons.append("required_check_missing_or_ambiguous")
                continue
            run = matches[0]
            if run.get("head_sha") != sha or run.get("status") != "completed" or run.get("conclusion") != "success":
                reasons.append("required_check_not_successful")
                continue
            completed = run.get("completed_at")
            try:
                stamp = datetime.fromisoformat(completed.replace("Z", "+00:00"))
                age = ((now or datetime.now(timezone.utc)) - stamp).total_seconds()
                if stamp.utcoffset() is None or not 0 <= age <= max_age:
                    raise ValueError("invalid check age")
            except (AttributeError, ValueError, TypeError, OverflowError):
                reasons.append("required_check_completion_unqualified")
                continue
            observations.append({
                "context": name, "app_id": app, "head_sha": sha,
                "conclusion": "success", "completed_at": completed,
            })
        if not isinstance(contexts, list) or any(not isinstance(name, str) for name in contexts):
            reasons.append("required_context_inventory_unverified")
        elif len(contexts) != len(set(contexts)) or set(contexts) != seen:
            reasons.append("required_context_inventory_mismatch")
    after = _get(token, branch_path)
    collected = now or datetime.now(timezone.utc)
    # Revalidate at the end of the provider read, not just when each row arrived.
    if any(not 0 <= (collected - datetime.fromisoformat(row["completed_at"].replace("Z", "+00:00"))).total_seconds() <= max_age
           for row in observations):
        reasons.append("required_check_completion_unqualified")
    if after != before:
        reasons.append("branch_or_policy_changed_during_read")
    return {
        "repository": repository,
        "branch": branch,
        "source_sha": sha,
        "observed_at": collected.isoformat(),
        "checks": observations,
        "reasons": sorted(set(reasons)),
        "required_checks_observed": not reasons,
        "publication_authorized": False,
        "coverage_certified": False,
    }
