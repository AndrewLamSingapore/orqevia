"""Bind lifecycle claims to recent, hash-checked functional execution evidence.

Evidence indexes are administrator-controlled local files. This checks their
source, scope, freshness and original receipt bytes. It is not remote attestation
or protection against an administrator rewriting both the index and its evidence.
"""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

_HASH = re.compile(r"[a-f0-9]{64}\Z")
_REVISION = re.compile(r"[a-f0-9]{40}\Z")
MAX_INDEX_BYTES = 256_000
MAX_EVIDENCE_BYTES = 16 * 1024 * 1024


def _timestamp(value):
    if not isinstance(value, str):
        raise ValueError("INVALID_EVIDENCE_WINDOW")
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None:
        raise ValueError("Evidence timestamp must include a timezone")
    return result


def _strict_json(raw):
    def object_pairs(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("DUPLICATE_JSON_KEY")
            result[key] = value
        return result

    def reject_constant(_value):
        raise ValueError("INVALID_JSON_CONSTANT")

    def finite_float(value):
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("INVALID_JSON_CONSTANT")
        return number

    def check_depth(value, depth=0):
        if depth > 64:
            raise ValueError("EVIDENCE_NESTING_EXCEEDED")
        if isinstance(value, dict):
            for child in value.values():
                check_depth(child, depth + 1)
        elif isinstance(value, list):
            for child in value:
                check_depth(child, depth + 1)

    try:
        value = json.loads(raw, object_pairs_hook=object_pairs, parse_constant=reject_constant, parse_float=finite_float)
        check_depth(value)
        return value
    except (RecursionError, UnicodeError) as error:
        raise ValueError("INVALID_EVIDENCE_JSON") from error


def apply_evidence(registry, index, evidence_root: Path, *, runtime_revision: str, now=None):
    """Return an independent catalog snapshot; never alter the source catalog."""
    result = deepcopy(registry)
    now = now or datetime.now(timezone.utc)
    root = Path(evidence_root).resolve()
    if not isinstance(index, dict) or index.get("schema") != "orqevia.fabric-evidence.v1":
        raise ValueError("Unsupported fabric evidence index")
    observations = index.get("observations")
    if not isinstance(observations, list) or len(observations) > 36:
        raise ValueError("Invalid fabric evidence count")
    by_id = {item["id"]: item for item in result["fabrics"]}
    seen = set()
    for observation in observations:
        if (not isinstance(observation, dict) or not isinstance(observation.get("fabric_id"), str)
                or observation["fabric_id"] not in by_id):
            raise ValueError("Unknown fabric observation")
        identifier = observation["fabric_id"]
        if identifier in seen:
            raise ValueError("Duplicate fabric observation")
        seen.add(identifier)
        item = by_id[identifier]
        item["verification"] = {"status": "UNVERIFIED", "reason": "INVALID_EVIDENCE"}
        # An unavailable fabric cannot become implemented just because a receipt exists.
        if item["state"] not in {"IMPLEMENTED", "VERIFIED", "DEGRADED", "FAILED"}:
            continue
        item["state"] = "IMPLEMENTED"
        try:
            if not _REVISION.fullmatch(runtime_revision) or observation["runtime_revision"] != runtime_revision:
                raise ValueError("SOURCE_MISMATCH")
            if observation["version"] != item["version"]:
                raise ValueError("VERSION_MISMATCH")
            if (
                observation["kind"] != "FUNCTIONAL"
                or not isinstance(observation["scope"], str)
                or not observation["scope"].strip()
            ):
                raise ValueError("FUNCTIONAL_EVIDENCE_REQUIRED")
            observed = _timestamp(observation["observed_at"])
            expires = _timestamp(observation["expires_at"])
            if observed > now or not 0 < (expires - observed).total_seconds() <= 86400:
                raise ValueError("INVALID_EVIDENCE_WINDOW")
            relative_path = observation["path"]
            if not isinstance(relative_path, str) or not relative_path or Path(relative_path).is_absolute():
                raise ValueError("INVALID_EVIDENCE_PATH")
            path = root / relative_path
            resolved = path.resolve(strict=True)
            if path.is_symlink() or not resolved.is_relative_to(root) or not resolved.is_file():
                raise ValueError("INVALID_EVIDENCE_PATH")
            # Reject intermediate symlinks, even when they currently point inside root.
            relative = path.relative_to(root)
            cursor = root
            for part in relative.parts:
                if part in {".", ".."}:
                    raise ValueError("INVALID_EVIDENCE_PATH")
                cursor = cursor / part
                if cursor.is_symlink():
                    raise ValueError("INVALID_EVIDENCE_PATH")
            if resolved.stat().st_size > MAX_EVIDENCE_BYTES or not _HASH.fullmatch(observation["sha256"]):
                raise ValueError("INVALID_EVIDENCE_SIZE_OR_HASH")
            with resolved.open("rb") as handle:
                raw = handle.read(MAX_EVIDENCE_BYTES + 1)
            if len(raw) > MAX_EVIDENCE_BYTES:
                raise ValueError("INVALID_EVIDENCE_SIZE_OR_HASH")
            if hashlib.sha256(raw).hexdigest() != observation["sha256"]:
                raise ValueError("EVIDENCE_HASH_MISMATCH")
            receipt = _strict_json(raw)
            if not isinstance(receipt, dict) or receipt.get("status") not in ("PASS", "FAIL"):
                raise ValueError("EXECUTED_RECEIPT_REQUIRED")
            # A receipt must bind itself to the exact fabric/version/source/window.
            for field in ("fabric_id", "version", "runtime_revision", "kind", "scope", "observed_at", "expires_at"):
                if receipt.get(field) != observation[field]:
                    raise ValueError("RECEIPT_BINDING_MISMATCH")
            checks = receipt.get("checks")
            if (
                not isinstance(checks, list)
                or not checks
                or not all(
                    isinstance(check, dict)
                    and isinstance(check.get("name"), str)
                    and check["name"].strip()
                    and check.get("status") in ("PASS", "FAIL")
                    for check in checks
                )
            ):
                raise ValueError("EXECUTED_CHECKS_REQUIRED")
            if expires <= now:
                item.update(state="DEGRADED", verification={"status": "EXPIRED", "reason": "EVIDENCE_EXPIRED"})
                continue
            passed = receipt["status"] == "PASS" and all(check["status"] == "PASS" for check in checks)
            # A scoped PASS does not imply every registered operation was exercised.
            # Legacy receipts can cover one exact declared scope; ambiguous descriptions
            # remain scoped evidence without operation coverage. Explicit check bindings
            # are optional and must match the registered operation AND its exact scope.
            operations = item.get("runtime_contract", {}).get("operations", [])
            covered = []
            if passed:
                matches = [op["operation"] for op in operations if op["scope"] == observation["scope"]]
                if len(matches) == 1:
                    covered.extend(matches)
                for op in operations:
                    if any(
                        check.get("operation") == op["operation"] and check.get("scope") == op["scope"]
                        for check in checks
                    ) and op["operation"] not in covered:
                        covered.append(op["operation"])
            item["state"] = "VERIFIED" if passed else "FAILED"
            item["verification"] = {
                "status": "PASS" if passed else "FAIL",
                "scope": observation["scope"],
                "observed_at": observation["observed_at"],
                "expires_at": observation["expires_at"],
                "runtime_revision": runtime_revision,
                "evidence_sha256": observation["sha256"],
                "covered_operations": sorted(covered),
            }
        except (KeyError, TypeError, ValueError, OSError, OverflowError, RecursionError) as error:
            reason = (
                str(error)
                if isinstance(error, ValueError) and re.fullmatch(r"[A-Z_]+", str(error))
                else "INVALID_EVIDENCE"
            )
            item["verification"] = {"status": "UNVERIFIED", "reason": reason}
    result["verification_context"] = {
        "runtime_revision": runtime_revision,
        "observed_at": now.isoformat(),
        "scope": "local functional receipts; not hardware or independent AI attestation",
    }
    return result


def load_evidence(path: Path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_INDEX_BYTES:
        raise ValueError("Evidence index unavailable or oversized")
    with path.open("rb") as handle:
        raw = handle.read(MAX_INDEX_BYTES + 1)
    if len(raw) > MAX_INDEX_BYTES:
        raise ValueError("Evidence index unavailable or oversized")
    return _strict_json(raw.decode("utf-8"))
