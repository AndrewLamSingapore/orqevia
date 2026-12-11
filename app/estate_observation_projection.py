"""Bounded owner-only projection of an operator-configured estate receipt.

The configured file is a deployment trust boundary, not a signature or live
provider connection. Never use the report to grant authority or certify health.
"""

from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path

_SCHEMA = "orqevia.estate-cloud-observation.v1"
_REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
_SHA = re.compile(r"[0-9a-f]{40}")
_MAX_BYTES = 65536
_TTL = 900


def _time(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("invalid timestamp")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("timezone required")
    return result.astimezone(timezone.utc)


def _fresh(value, now):
    delta = (now - _time(value)).total_seconds()
    return -5 <= delta <= _TTL


def unavailable(state="UNAVAILABLE"):
    return {
        "schema": _SCHEMA,
        "state": state,
        "repositories": [],
        "runtime_verified": False,
        "publication_authorized": False,
        "execution_authorized": False,
        "coverage_certified": False,
        "provenance": "OPERATOR_CONFIGURED_FILE_NOT_INDEPENDENTLY_AUTHENTICATED",
    }


def project(report, now=None):
    """Allowlist fields; reject malformed, stale or authority-bearing input."""
    now = now or datetime.now(timezone.utc)
    try:
        if not isinstance(report, dict) or report.get("schema") != _SCHEMA:
            return unavailable()
        if any(
            report.get(k) is not False
            for k in ("runtime_verified", "publication_authorized", "execution_authorized", "coverage_certified")
        ):
            return unavailable()
        if report.get("collection_status") not in ("OBSERVED", "PARTIAL"):
            return unavailable()
        if not _fresh(report.get("completed_at"), now):
            return unavailable("STALE")
        rows = report.get("repositories")
        if not isinstance(rows, list) or not 0 < len(rows) <= 20:
            return unavailable()
        result = unavailable("REPORTED")
        result["completed_at"] = _time(report["completed_at"]).isoformat()
        result["collection_status"] = report["collection_status"]
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                return unavailable()
            name = row.get("repository")
            if not isinstance(name, str) or len(name) > 200 or not _REPO.fullmatch(name) or name.casefold() in seen:
                return unavailable()
            seen.add(name.casefold())
            source, deployed = row.get("source_sha"), row.get("deployed_source_sha")
            for sha in (source, deployed):
                if sha is not None and (not isinstance(sha, str) or not _SHA.fullmatch(sha)):
                    return unavailable()
            source_fresh = source is not None and _fresh(row.get("source_observed_at"), now)
            deployment_fresh = deployed is not None and _fresh(row.get("deployment_observed_at"), now)
            state = "UNAVAILABLE"
            if row.get("project") is None and row.get("alignment") == "NO_MAPPED_VERCEL_TARGET":
                state = "NO_MAPPED_VERCEL_TARGET"
            elif source_fresh and deployment_fresh:
                state = "MATCHED" if source == deployed else "DIFFERENT_REVISIONS"
            elif source is not None or deployed is not None:
                state = "PARTIAL_OR_STALE"
            result["repositories"].append(
                {
                    "repository": name,
                    "source_sha": source if source_fresh else None,
                    "deployed_source_sha": deployed if deployment_fresh else None,
                    "source_observed_at": _time(row["source_observed_at"]).isoformat() if source_fresh else None,
                    "deployment_observed_at": _time(row["deployment_observed_at"]).isoformat()
                    if deployment_fresh
                    else None,
                    "alignment": state,
                    "runtime_status": "UNVERIFIED",
                }
            )
        return result
    except (ValueError, TypeError, OverflowError):
        return unavailable()


def read_configured():
    path = os.environ.get("ORQEVIA_ESTATE_RECEIPT_PATH")
    if not path:
        return unavailable("NOT_CONFIGURED")
    try:
        receipt = Path(path)
        if not receipt.is_absolute() or receipt.is_symlink() or not receipt.is_file():
            return unavailable()
        with receipt.open("rb") as handle:
            raw = handle.read(_MAX_BYTES + 1)
        if len(raw) > _MAX_BYTES:
            return unavailable()

        def pairs(items):
            result = {}
            for key, value in items:
                if key in result:
                    raise ValueError("duplicate key")
                result[key] = value
            return result

        return project(json.loads(raw, object_pairs_hook=pairs))
    except (OSError, ValueError, RecursionError):
        return unavailable()
