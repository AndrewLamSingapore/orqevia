"""Offline metadata preflight for externally held-out numerical evaluations.

This checks declared identifiers and observation fingerprints, not their truth,
and grants no training, deployment, or model approval authority.
"""

import hashlib
import json
import re
from datetime import datetime, timezone

PARTITIONS = ("train", "validation", "test")
MAX_ROWS = 10_000
SHA256 = re.compile(r"[0-9a-f]{64}")


def _identifier(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 128 or value != value.strip():
        raise ValueError("invalid partition identifier")
    return value


def _timestamp(value):
    if not isinstance(value, str) or len(value) > 64:
        raise ValueError("invalid observation timestamp")
    try:
        result = datetime.fromisoformat(value)
        if result.utcoffset() is None:
            raise ValueError("timestamp requires timezone")
        return result.astimezone(timezone.utc)
    except (ValueError, OverflowError) as exc:
        raise ValueError("invalid observation timestamp") from exc


def audit_partitions(partitions, *, grouped=True, chronological=False):
    """Require disjoint row identities and fingerprints; optionally groups/time.

    Caller supplies a stable source observation digest (not a digest of the
    split name). Grouping and chronology are independent, explicitly selected
    constraints. Repeated observations inside one split are allowed only when
    row IDs differ; repeated fingerprints across splits are rejected.
    """
    if type(grouped) is not bool or type(chronological) is not bool or not (grouped or chronological):
        raise ValueError("select grouped and/or chronological evaluation")
    if not isinstance(partitions, dict) or set(partitions) != set(PARTITIONS):
        raise ValueError("exactly three named partitions required")
    if any(not isinstance(partitions[name], list) or not partitions[name] for name in PARTITIONS):
        raise ValueError("each partition requires rows")
    if sum(len(partitions[name]) for name in PARTITIONS) > MAX_ROWS:
        raise ValueError("partition manifest exceeds row limit")
    required = {"row_id", "observation_sha256"}
    if grouped:
        required.add("group_id")
    if chronological:
        required.add("observed_at")
    all_ids = set()
    fingerprint_owner = {}
    group_owner = {}
    normalized = {}
    ranges = {}
    for name in PARTITIONS:
        rows = []
        dates = []
        for raw in partitions[name]:
            if not isinstance(raw, dict) or set(raw) != required:
                raise ValueError("invalid partition row fields")
            row_id = _identifier(raw["row_id"])
            fingerprint = raw["observation_sha256"]
            if not isinstance(fingerprint, str) or not SHA256.fullmatch(fingerprint):
                raise ValueError("invalid observation fingerprint")
            if row_id in all_ids:
                raise ValueError("duplicate row identity")
            all_ids.add(row_id)
            if fingerprint_owner.setdefault(fingerprint, name) != name:
                raise ValueError("observation fingerprint crosses partitions")
            row = {"row_id": row_id, "observation_sha256": fingerprint}
            if grouped:
                group_id = _identifier(raw["group_id"])
                if group_owner.setdefault(group_id, name) != name:
                    raise ValueError("group crosses partitions")
                row["group_id"] = group_id
            if chronological:
                observed = _timestamp(raw["observed_at"])
                dates.append(observed)
                row["observed_at"] = observed.isoformat()
            rows.append(row)
        normalized[name] = sorted(rows, key=lambda row: row["row_id"])
        if chronological:
            ranges[name] = (min(dates), max(dates))
    if chronological:
        for left, right in zip(PARTITIONS, PARTITIONS[1:]):
            if ranges[left][1] >= ranges[right][0]:
                raise ValueError("chronological partitions overlap or reverse")
    manifest = {
        "schema": "orqevia.mlp.external-evaluation-partitions.v1",
        "grouped": grouped,
        "chronological": chronological,
        "partitions": normalized,
    }
    digest = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {
        "schema": manifest["schema"],
        "manifest_sha256": digest,
        "counts": {name: len(normalized[name]) for name in PARTITIONS},
        "grouped": grouped,
        "chronological": chronological,
        "metadata_checks_passed": True,
        "production_qualified": False,
        "action_authorized": False,
    }
