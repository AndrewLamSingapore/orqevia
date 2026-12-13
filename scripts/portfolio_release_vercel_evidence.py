"""Read-only Vercel project and deployment observations; never authorizes release."""

from datetime import datetime, timezone
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from scripts.portfolio_release_github_evidence import EvidenceUnavailable, decode_provider_json

_TEAM = re.compile(r"team_[A-Za-z0-9]+")
_PROJECT = re.compile(r"prj_[A-Za-z0-9]+")
_DEPLOYMENT = re.compile(r"dpl_[A-Za-z0-9]+")
_SHA = re.compile(r"[0-9a-f]{40}")
_REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_MAX_BODY = 8 * 1024 * 1024
_MAX_PAGES = 20


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get(token, team, path, params=None):
    if not isinstance(team, str) or not _TEAM.fullmatch(team):
        raise EvidenceUnavailable("Vercel team identity unavailable")
    if not isinstance(token, str) or not token or any(c.isspace() for c in token):
        raise EvidenceUnavailable("Vercel credential unavailable")
    url = "https://api.vercel.com" + path + "?" + urlencode({**(params or {}), "teamId": team})
    request = Request(url, headers={"Authorization": "Bearer " + token, "Accept": "application/json"}, method="GET")
    try:
        with build_opener(_NoRedirect()).open(request, timeout=15) as response:
            body = response.read(_MAX_BODY + 1)
            if len(body) > _MAX_BODY:
                raise EvidenceUnavailable("Vercel response exceeds bound")
            result = decode_provider_json(body)
            if not isinstance(result, dict):
                raise EvidenceUnavailable("Malformed Vercel response")
            return result
    except (HTTPError, URLError, OSError, ValueError):
        raise EvidenceUnavailable("Vercel read unavailable") from None


def discover_projects(token, team):
    """Discover visible team project IDs; missing or inconsistent pages hold."""
    result = {}
    cursor = None
    seen = set()
    for _ in range(_MAX_PAGES):
        params = {"limit": 100}
        if cursor is not None:
            params["from"] = cursor
        response = _get(token, team, "/v9/projects", params)
        rows = response.get("projects")
        pagination = response.get("pagination")
        if not isinstance(rows, list) or len(rows) > 100 or not isinstance(pagination, dict):
            raise EvidenceUnavailable("Malformed Vercel project page")
        if type(pagination.get("count")) is not int or pagination["count"] != len(rows):
            raise EvidenceUnavailable("Vercel project count mismatch")
        for row in rows:
            project = row.get("id") if isinstance(row, dict) else None
            if not isinstance(project, str) or not _PROJECT.fullmatch(project) or project in result:
                raise EvidenceUnavailable("Invalid or duplicate Vercel project")
            name = row.get("name")
            if not isinstance(name, str) or not name:
                raise EvidenceUnavailable("Vercel project name unavailable")
            result[project] = name
        cursor = pagination.get("next")
        if cursor is None:
            return {
                "projects": result,
                "coverage_certified": False,
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "publication_authorized": False,
            }
        if type(cursor) is not int or cursor <= 0 or cursor in seen or not rows:
            raise EvidenceUnavailable("Invalid Vercel pagination cursor")
        seen.add(cursor)
    raise EvidenceUnavailable("Vercel pagination bound reached")


def observe_production(token, team, project, repository):
    """Require an explicit production pointer; never infer production from recency."""
    if not isinstance(project, str) or not _PROJECT.fullmatch(project):
        raise EvidenceUnavailable("Invalid Vercel project")
    if not isinstance(repository, str) or not _REPOSITORY.fullmatch(repository):
        raise EvidenceUnavailable("Invalid repository")
    path = "/v9/projects/" + project
    before = _get(token, team, path)
    if before.get("id") != project or before.get("accountId") != team:
        raise EvidenceUnavailable("Vercel project scope mismatch")
    link = before.get("link")
    owner, repo = repository.split("/")
    if (
        not isinstance(link, dict)
        or link.get("type") != "github"
        or link.get("org") != owner
        or link.get("repo") != repo
    ):
        raise EvidenceUnavailable("Git project mapping unverified")
    targets = before.get("targets")
    production = targets.get("production") if isinstance(targets, dict) else None
    deployment = production.get("id") if isinstance(production, dict) else None
    if not isinstance(deployment, str) or not _DEPLOYMENT.fullmatch(deployment):
        raise EvidenceUnavailable("Production pointer unavailable")
    details = _get(token, team, "/v13/deployments/" + deployment)
    if (
        details.get("id") != deployment
        or details.get("projectId") != project
        or details.get("target") != "production"
        or details.get("readyState") != "READY"
    ):
        raise EvidenceUnavailable("Production deployment unqualified")
    meta = details.get("meta")
    sha = meta.get("githubCommitSha") if isinstance(meta, dict) else None
    if (
        not isinstance(sha, str)
        or not _SHA.fullmatch(sha)
        or meta.get("githubOrg") != owner
        or meta.get("githubRepo") != repo
    ):
        raise EvidenceUnavailable("Deployment source unverified")
    after = _get(token, team, path)
    if any(after.get(key) != before.get(key) for key in ("id", "accountId", "link", "targets")):
        raise EvidenceUnavailable("Production pointer or project scope changed")
    return {
        "project": project,
        "repository": repository,
        "deployment": deployment,
        "source_sha": sha,
        "observed_at": datetime.now(timezone.utc).isoformat(),
        "artifact_sha256": None,
        "quota_verified": False,
        "public_alias_verified": False,
        "publication_authorized": False,
    }
