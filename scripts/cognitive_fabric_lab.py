"""Isolated synthetic neuro-symbolic qualification fixture, not a runtime route.

A model adapter may eventually supply a proposal; no model is called here.
The owning execution lab produces an evidence receipt. A separate symbolic
checker verifies integer capacity constraints and challenges the proposal.
No operational authority is created, and no external data is accepted.
"""

from __future__ import annotations

import copy

from app.evidence_product import validate_receipt
from scripts.public_execution_lab import bounded_integer, execute

FIELDS = {"quantity", "units_per_batch", "batches", "unused_capacity"}


def valid_capacity(value: object, quantity: int, units: int) -> bool:
    """Check an exact bounded schema and the minimal-capacity invariant."""
    if type(value) is not dict or set(value) != FIELDS:
        return False
    if any(type(value[key]) is not int for key in FIELDS):
        return False
    if value["quantity"] != quantity or value["units_per_batch"] != units:
        return False
    batches, unused = value["batches"], value["unused_capacity"]
    return (
        1 <= batches <= quantity
        and 0 <= unused < units
        and (batches - 1) * units < quantity <= batches * units
        and batches * units - quantity == unused
    )


def reconcile(quantity: str, units: str, proposal: object = None) -> dict:
    """Reconcile an untrusted proposal with local synthetic evidence.

    A matching proposal is constraint-consistent, not independently true,
    authenticated, authorized or proof of neural competency.
    """
    q, u = bounded_integer(quantity), bounded_integer(units)
    evidence = execute(quantity, units)
    receipt = evidence["receipt"]
    result = evidence["result"]
    check = validate_receipt(receipt)
    envelope = receipt["envelope"]
    observations = envelope["observations"]
    if (
        check["verdict"] != "VALID"
        or evidence["ledger_check"]["verdict"] != "VALID"
        or envelope["verification"]["state"] != "PARTIAL"
        or receipt["signature"] is not None
        or len(observations) != 1
        or not valid_capacity(result, q, u)
        or not valid_capacity(observations[0]["value"], q, u)
        or observations[0]["value"] != result
    ):
        return {"status": "EVIDENCE_REJECTED", "result": None, "execution_authorized": False}
    if proposal is None:
        status = "NO_PROPOSAL"
    elif not valid_capacity(proposal, q, u) or proposal != result:
        status = "PROPOSAL_REJECTED"
    else:
        status = "CONSTRAINT_CONSISTENT"
    return {
        "status": status,
        "result": copy.deepcopy(result),
        "receipt": receipt,
        "receipt_integrity": check["verdict"],
        "evidence_state": "PARTIAL",
        "execution_authorized": False,
        "model_invoked": False,
        "scope": "synthetic capacity only; no external truth or authority",
    }
