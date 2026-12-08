"""Operator-local durable mission reservation and runtime revision observation.

No server-side idempotency guarantee or attestation. A reserved mission ID must
never be retried automatically, including after a crash or transport failure.
"""

import os
import re
import secrets
from pathlib import Path

from scripts.studio_inventory_intelligence_canary import canonical, sha, valid_id


def observe_revision(call, expected):
    if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{40}", expected):
        raise ValueError("exact deployed revision required")
    challenge = secrets.token_hex(16)
    context = "studio-inventory-qualification:" + challenge
    expected_content = canonical(sha(context.encode("utf-8")))
    reply = call(
        "POST",
        "/api/agents/dispatch",
        {
            "capability": "responsibility.a19",
            "objective": "Compute a synthetic revision preflight digest.",
            "context": context,
            "deterministic_operation": "sha256",
            "classification": "R0",
            "data_classification": "LOCAL_ONLY",
            "priority": "low",
            "max_cost_usd": 0,
        },
    )
    if (
        reply.get("state") != "COMPLETED"
        or reply.get("model_calls") != 0
        or reply.get("execution_model") != "DETERMINISTIC"
        or reply.get("agent_id") != "a19"
        or reply.get("capability") != "responsibility.a19"
        or reply.get("runtime_source_revision") != expected
        or not valid_id(reply.get("task_id"))
    ):
        raise ValueError("runtime revision unavailable or mismatched")
    # The existing ArtifactFactory hashes JSON bytes, not the unencoded digest.
    artifact = reply.get("artifact")
    if (
        not isinstance(artifact, dict)
        or not isinstance(artifact.get("artifact_id"), str)
        or not re.fullmatch(r"[0-9a-f]{32}", artifact["artifact_id"])
        or artifact.get("task_id") != reply["task_id"]
        or artifact.get("creator_agents") != ["a19"]
        or artifact.get("runtime_revision") != expected
        or artifact.get("type") != "json"
        or artifact.get("validation_state") != "STRUCTURE_VALIDATED"
        or artifact.get("delivery_state") != "AVAILABLE"
        or artifact.get("sha256") != sha(expected_content)
        or artifact.get("bytes") != len(expected_content)
    ):
        raise ValueError("runtime artifact does not bind the fresh observation")
    return {
        "source_revision": expected,
        "task_id": reply["task_id"],
        "model_calls": 0,
        "artifact_id": artifact["artifact_id"],
        "artifact_sha256": artifact["sha256"],
        "challenge_sha256": sha(context.encode("utf-8")),
    }


def sync_directory(path):
    # Fail closed on a host/filesystem without directory durability support.
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_new(path, value):
    with path.open("xb") as stream:
        stream.write(canonical(value) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(path.parent)


def guarded_mission(call, checkout, mission_id, expected_revision, journal_root, run):
    if not valid_id(mission_id):
        raise ValueError("canonical mission UUID required")
    if not isinstance(expected_revision, str) or not re.fullmatch(r"[0-9a-f]{40}", expected_revision):
        raise ValueError("exact deployed revision required")
    root = Path(journal_root)
    if not root.is_dir() or root.is_symlink():
        raise ValueError("private operator-owned journal directory required")
    if os.name != "posix" or root.stat().st_mode & 0o077 or root.stat().st_uid != os.getuid():
        raise ValueError("journal must be owner-only on a supported POSIX host")
    # Atomic, durable reservation in a single operator-controlled directory.
    # A crash after this step leaves a permanent no-replay marker.
    slot = root / mission_id
    slot.mkdir(mode=0o700)
    sync_directory(root)
    write_new(slot / "reservation.json", {"mission_id": mission_id, "expected_revision": expected_revision})
    receipt = {
        "mission_id": mission_id,
        "expected_revision": expected_revision,
        "classification": "OWNER_LOCAL_RESERVATION_NOT_ATTESTATION",
        "state": "INCOMPLETE",
    }
    try:
        receipt["preflight"] = observe_revision(call, expected_revision)
        result = run(call, checkout)
        receipt["mission"] = result
        receipt["postflight"] = observe_revision(call, expected_revision)
        if any(
            receipt["preflight"][key] == receipt["postflight"][key]
            for key in ("task_id", "artifact_id", "challenge_sha256")
        ):
            raise ValueError("runtime observation replay")
        if result.get("state") == "BOUNDED_MISSION_OBSERVED":
            receipt["state"] = "BOUNDED_MISSION_OBSERVED"
    except Exception:
        receipt["reason"] = "revision_or_mission_incomplete"
    receipt["receipt_sha256"] = sha(canonical(receipt))
    write_new(slot / "receipt.json", receipt)
    return receipt
