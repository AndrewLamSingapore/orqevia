"""Offline-only civilian architecture envelope fixture; never grants authority."""

import hashlib
import json
import math
import re
from datetime import datetime, timedelta, timezone

SCHEMA = "orqevia.civilian.observation.synthetic.v1"
FIELDS = {
    "schema",
    "domain",
    "id",
    "observed_at",
    "ingested_at",
    "metric",
    "unit",
    "value",
    "quality",
    "scope",
    "sha256",
}


def digest(record):
    payload = {key: value for key, value in record.items() if key != "sha256"}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def _utc(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", value):
        raise ValueError("UTC timestamp required")
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def inspect_observation(raw, *, now):
    """Inspect a bounded synthetic temperature observation, not real ingress."""
    if type(raw) is not bytes or not 0 < len(raw) <= 4096:
        raise ValueError("fixture byte budget")
    if not isinstance(now, datetime) or now.tzinfo != timezone.utc:
        raise ValueError("trusted UTC clock required")
    try:
        record = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (UnicodeError, RecursionError) as exc:
        raise ValueError("invalid fixture encoding") from exc
    if type(record) is not dict or set(record) != FIELDS:
        raise ValueError("unexpected fields")
    if (record["schema"], record["domain"], record["scope"]) != (SCHEMA, "velyqua", "synthetic_observation_only"):
        raise ValueError("unsupported schema, domain or scope")
    if not isinstance(record["id"], str) or not re.fullmatch(r"fixture-[a-z0-9-]{1,64}", record["id"]):
        raise ValueError("invalid fixture identity")
    if (record["metric"], record["unit"], record["quality"]) != ("water_temperature", "Cel", "synthetic"):
        raise ValueError("unsupported metric, unit or quality")
    value = record["value"]
    if type(value) not in (int, float) or not -10 <= value <= 100 or not math.isfinite(value):
        raise ValueError("invalid numeric fixture")
    observed, ingested = _utc(record["observed_at"]), _utc(record["ingested_at"])
    if not now - timedelta(minutes=15) <= observed <= ingested <= now:
        raise ValueError("stale, future or inverted timestamps")
    if not isinstance(record["sha256"], str) or digest(record) != record["sha256"]:
        raise ValueError("fixture digest mismatch")
    return {
        "observation_sha256": record["sha256"],
        "status": "synthetic_only",
        "provenance": "self_reported_unverified",
        "action_authorized": False,
    }
