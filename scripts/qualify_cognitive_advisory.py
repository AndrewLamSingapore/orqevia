"""Python-only, disposable advisory contract qualification; no runtime route.

Only synthetic capacity tasks are supported. The model-facing request carries
inputs, not the reference answer. The trusted local caller retains the checked
reference and passes untrusted response bytes to review. No model is invoked.
"""

from __future__ import annotations

import hashlib
import json
import math
import secrets
from dataclasses import dataclass

from app.metacognition import brier_score, expected_calibration_error
from scripts.cognitive_fabric_lab import reconcile, valid_capacity

SCHEMA = "orqevia.synthetic-advisory.v1"
MAX_WIRE = 4096


def digest(value):
    wire = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")
    return hashlib.sha256(wire).hexdigest()


def unique(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError("duplicate key")
        out[key] = value
    return out


@dataclass(frozen=True)
class Challenge:
    quantity: int
    units: int
    request_id: str
    evidence_sha256: str


def prepare(quantity: str, units: str):
    evidence = reconcile(quantity, units)
    if evidence["status"] != "NO_PROPOSAL" or evidence["receipt_integrity"] != "VALID":
        raise ValueError("local evidence unavailable")
    result = evidence["result"]
    challenge = Challenge(
        result["quantity"], result["units_per_batch"], secrets.token_hex(16), digest(evidence["receipt"])
    )
    return challenge, request(challenge)


def request(challenge):
    body = {
        "schema": SCHEMA,
        "scope": "synthetic-read-only",
        "request_id": challenge.request_id,
        "evidence_sha256": challenge.evidence_sha256,
        "quantity": challenge.quantity,
        "units_per_batch": challenge.units,
    }
    return {**body, "request_sha256": digest(body)}


def outcome(status, confidence=None):
    return {
        "status": status,
        "reported_confidence": confidence,
        "confidence_calibrated": False,
        "execution_authorized": False,
        "external_action_executed": False,
    }


def review(challenge: Challenge, wire: bytes):
    """A response cannot assert authority or replace the trusted challenge."""
    if type(wire) is not bytes or not 1 <= len(wire) <= MAX_WIRE:
        return outcome("INVALID_RESPONSE")
    try:
        data = json.loads(wire.decode("utf-8"), object_pairs_hook=unique)
        fields = {"schema", "request_sha256", "evidence_sha256", "decision", "result", "confidence"}
        if type(data) is not dict or set(data) != fields:
            return outcome("INVALID_RESPONSE")
        if (
            data["schema"] != SCHEMA
            or data["request_sha256"] != request(challenge)["request_sha256"]
            or data["evidence_sha256"] != challenge.evidence_sha256
        ):
            return outcome("BINDING_REJECTED")
        if data["decision"] == "ABSTAIN":
            if data["result"] is not None or data["confidence"] is not None:
                return outcome("INVALID_RESPONSE")
            return outcome("ABSTAINED")
        if data["decision"] != "PROPOSE":
            return outcome("INVALID_RESPONSE")
        p = data["confidence"]
        if type(p) not in (int, float) or not 0 <= p <= 1 or not math.isfinite(p):
            return outcome("INVALID_RESPONSE")
        if not valid_capacity(data["result"], challenge.quantity, challenge.units):
            return outcome("CONSTRAINT_REJECTED", p)
        return outcome("CONSTRAINT_CONSISTENT", p)
    except (ValueError, TypeError, UnicodeError, RecursionError, OverflowError):
        return outcome("INVALID_RESPONSE")


def evaluate_fixture_cases(cases):
    """Metrics on explicitly labelled synthetic responses, not model performance.

    Each row contains a review result and an independently preassigned boolean
    label for proposal correctness. Abstentions and malformed responses remain
    in coverage denominator but not the calibration sample.
    """
    rows = list(cases)
    if not rows:
        raise ValueError("empty evaluation")
    scored = []
    accepted = 0
    correct_accepted = 0
    for result, correct in rows:
        if type(correct) is not bool:
            raise ValueError("boolean ground truth required")
        p = result["reported_confidence"]
        if p is not None:
            scored.append((p, correct))
        if result["status"] == "CONSTRAINT_CONSISTENT":
            accepted += 1
            correct_accepted += int(correct)
    return {
        "scope": "SYNTHETIC_FIXTURE_ONLY",
        "model_invoked": False,
        "total": len(rows),
        "scored": len(scored),
        "accepted": accepted,
        "coverage": accepted / len(rows),
        "accepted_accuracy": correct_accepted / accepted if accepted else None,
        "brier": brier_score(scored) if scored else None,
        "ece": expected_calibration_error(scored) if scored else None,
        "calibration_established": False,
    }
