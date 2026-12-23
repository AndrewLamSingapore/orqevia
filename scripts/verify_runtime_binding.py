"""Offline consistency check of independently captured runtime/attempt evidence.

The observer and approval source must already be trusted. This module does not
capture or authenticate evidence, attest loaded weights, or grant execution.
"""

import hashlib
import json
import re

_HEX = re.compile(r"[0-9a-f]{64}")
_ID = re.compile(r"[A-Za-z0-9._:-]{1,256}")
_ANCHOR = {"host_id", "image_id", "volume", "manifest_sha256"}
_GENERATION = {"boot_id", "container_id", "pid", "started_ns", "restart_count"}
_SNAPSHOT = _ANCHOR | _GENERATION | {"model_path", "read_only", "observed_ns"}
_ATTEMPT = {"job_id", "attempt", "provider", "route", "request_wire_sha256"}
_OBSERVED = _ATTEMPT | _GENERATION | {"host_id", "request_ns", "response_ns", "response_sha256"}


def _require(condition):
    if not condition:
        raise ValueError("Runtime binding evidence missing or inconsistent")


def _shape(value, keys):
    _require(type(value) is dict and value.keys() == keys)


def _matches(pattern, value):
    return type(value) is str and pattern.fullmatch(value) is not None


def _uint(value):
    return type(value) is int and 0 <= value < 2**63


def verify(approved, before, after, attempt, observed, *, max_window_ns):
    """Join trusted observations, not caller assertions or runtime authorization.

    Times are from the same independently observed host monotonic clock; its
    process start time must use that clock too. The manifest digest must come
    from separately verified referenced bytes. The attempt is the durable
    queue dispatch projection, and observed is a separate transport witness.
    """
    for value, keys in (
        (approved, _ANCHOR),
        (before, _SNAPSHOT),
        (after, _SNAPSHOT),
        (attempt, _ATTEMPT),
        (observed, _OBSERVED),
    ):
        _shape(value, keys)
    _require(_matches(_ID, approved["host_id"]) and _matches(_ID, approved["volume"]))
    image = approved["image_id"]
    _require(type(image) is str and image.startswith("sha256:") and _matches(_HEX, image[7:]))
    _require(_matches(_HEX, approved["manifest_sha256"]))
    _require(_uint(max_window_ns) and max_window_ns > 0)
    for snapshot in (before, after):
        _require(all(snapshot[key] == approved[key] for key in _ANCHOR))
        _require(snapshot["model_path"] == "/root/.ollama/models" and snapshot["read_only"] is True)
        _require(_matches(_ID, snapshot["boot_id"]) and _matches(_HEX, snapshot["container_id"]))
        _require(all(_uint(snapshot[key]) for key in ("pid", "started_ns", "restart_count", "observed_ns")))
        _require(snapshot["pid"] > 0 and snapshot["started_ns"] <= snapshot["observed_ns"])
    _require(
        all(
            type(observed[key]) is type(before[key]) and observed[key] == before[key] == after[key]
            for key in _GENERATION | {"host_id"}
        )
    )
    _require(_matches(_ID, attempt["job_id"]) and _matches(_ID, attempt["provider"]))
    _require(_uint(attempt["attempt"]) and attempt["attempt"] > 0)
    _require(attempt["route"] in ("/api/chat", "/api/embeddings"))
    _require(_matches(_HEX, attempt["request_wire_sha256"]) and _matches(_HEX, observed["response_sha256"]))
    _require(all(type(observed[key]) is type(attempt[key]) and observed[key] == attempt[key] for key in _ATTEMPT))
    _require(_uint(observed["request_ns"]) and _uint(observed["response_ns"]))
    _require(before["observed_ns"] <= observed["request_ns"] <= observed["response_ns"] <= after["observed_ns"])
    _require(after["observed_ns"] - before["observed_ns"] <= max_window_ns)
    binding = {"approved": approved, "before": before, "after": after, "attempt": attempt, "observed": observed}
    raw = json.dumps(binding, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return {
        "scope": "OFFLINE_RUNTIME_BINDING_CONSISTENCY_ONLY",
        "binding_sha256": hashlib.sha256(raw).hexdigest(),
        "execution_authority": False,
        "model_provenance_verified": False,
    }
