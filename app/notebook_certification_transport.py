"""Local-only transport and redacted configuration checks for notebook certification."""

from __future__ import annotations

import hashlib
import hmac
import json
import urllib.parse
import urllib.request
from collections.abc import Mapping

from .agent_registry import registered_agent_ids


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def local_base(value: str) -> str:
    base = value.rstrip("/")
    parsed = urllib.parse.urlsplit(base)
    try:
        valid = (
            parsed.scheme in {"http", "https"}
            and parsed.hostname in {"127.0.0.1", "::1", "localhost"}
            and parsed.username is None
            and parsed.password is None
            and not parsed.path
            and not parsed.query
            and not parsed.fragment
            and parsed.port is not None
            and 1 <= parsed.port <= 65535
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("Certification requires an explicit loopback origin and port")
    return base


def local_open(request, *, timeout: int):
    # Validate the request itself as well as the configured origin.
    parsed = urllib.parse.urlsplit(request.full_url)
    local_base(f"{parsed.scheme}://{parsed.netloc}")
    if parsed.fragment:
        raise ValueError("Unexpected certification URL fragment")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    return opener.open(request, timeout=timeout)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate credential identity")
        result[key] = value
    return result


def credential_preflight(env: Mapping[str, str]) -> dict:
    """Check configuration shape and digest bindings without network or secret output."""
    issues = []
    try:
        local_base(env.get("ORQEVIA_LOCAL_BASE_URL", "http://127.0.0.1:8000"))
    except ValueError:
        issues.append("invalid local certification origin")
    spine = env.get("ORQEVIA_SPINE_TOKEN", "").strip()
    admin = env.get("ORQEVIA_NOTEBOOK_ADMIN_TOKEN", "").strip()
    legacy = hmac.new(spine.encode(), b"orqevia-notebook-admin-v1", hashlib.sha256).hexdigest()
    if not (16 <= len(spine) <= 1024 and spine.isascii()):
        issues.append("invalid owner transport credential")
    if not (32 <= len(admin) <= 1024 and admin.isascii()) or admin in {spine, legacy}:
        issues.append("invalid independent notebook administrator credential")
    ids = registered_agent_ids(include_orchestrator=False)
    configured = 0
    try:
        raw = env.get("ORQEVIA_NOTEBOOK_CERT_AGENT_TOKENS_JSON", "")
        digest_json = env.get("ORQEVIA_NOTEBOOK_AGENT_TOKEN_SHA256_JSON", "")
        if not raw or not digest_json or max(len(raw), len(digest_json)) > 32768:
            raise ValueError("invalid credential registry")
        tokens = json.loads(raw, object_pairs_hook=_unique_object)
        digests = json.loads(digest_json, object_pairs_hook=_unique_object)
        if not isinstance(tokens, dict) or not isinstance(digests, dict):
            raise ValueError("invalid credential registry")
        if set(tokens) != ids or set(digests) != ids:
            issues.append("credential registry must cover all registered agents")
        for agent in ids:
            token = tokens.get(agent)
            digest = digests.get(agent)
            if (
                not isinstance(token, str)
                or not 32 <= len(token) <= 1024
                or not token.isascii()
                or token != token.strip()
                or token in {spine, admin, legacy}
                or not isinstance(digest, str)
            ):
                continue
            actual = hashlib.sha256(token.encode("ascii")).hexdigest()
            if digest.isascii() and hmac.compare_digest(actual, digest):
                configured += 1
        if len({value for value in tokens.values() if isinstance(value, str)}) != len(tokens):
            issues.append("agent credentials must be unique")
        if configured != len(ids):
            issues.append("one or more agent credential bindings are invalid")
    except (ValueError, TypeError, RecursionError):
        issues.append("invalid credential registry")
    return {
        "status": "PASS" if not issues else "FAIL",
        "scope": "offline credential configuration only",
        "registered_agents": len(ids),
        "valid_bindings": configured,
        "issues": issues,
    }
