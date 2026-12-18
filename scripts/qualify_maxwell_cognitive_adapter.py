"""Offline cross-repository qualification, never a public or runtime adapter.

Run with a trusted, disposable checkout of the pinned Maxwell revision.
Only exact reviewed estimator and demonstration-policy bytes may be used.
No customer records, pricing output, model calls, network or authority.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from types import ModuleType

from app.evidence_product import EvidenceLedger, action, validate_receipt
import tempfile

REVISION = "e096aef5232240dc96f6da90c7ae2557fc1c439e"
ESTIMATOR_BLOB = "fcb6647fab6a7989e457c2b74b73abdcdc787787"
POLICY_BLOB = "020dfb2665871d2a47da7c6cf62169567e55cc73"
FIXTURES = ((800, 20, 4, True), (200, 5, 3, False), (1, 1, 1, False), (100000, 20, 64, True))
NAMESPACE = "synthetic.maxwell.qualification"


def pinned_bytes(path: Path, expected: str) -> bytes:
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("Pinned source exceeds fixture bounds")
    blob = b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw
    if hashlib.sha1(blob, usedforsecurity=False).hexdigest() != expected:
        raise ValueError("Pinned source mismatch: " + path.name)
    return raw


def independent_workload(cartons: int, skus: int, crew: int, special: bool) -> dict:
    # Independent exact rational calculation of the pinned teaching policy.
    hours = Fraction(3, 4) + Fraction(cartons, 70) * (1 + Fraction(skus - 1, 100)) * (Fraction(5, 4) if special else 1)
    half_hours = -(-(hours * 2 / crew).numerator // (hours * 2 / crew).denominator)
    scaled = hours * 1000 + Fraction(1, 2)
    rounded = scaled.numerator // scaled.denominator
    return {
        "estimated_worker_hours": Decimal(rounded) / 1000,
        "planned_hours_per_worker": Decimal(half_hours) / 2,
        "billable_worker_hours": Decimal(half_hours * crew) / 2,
    }


def qualify(root: Path, cases=FIXTURES, *, operation="unstuff", container_size="40ft") -> dict:
    if not isinstance(cases, tuple) or not 1 <= len(cases) <= 64:
        raise ValueError("Bounded qualification cases required")
    if operation not in ("stuff", "unstuff") or container_size not in ("20ft", "40ft"):
        raise ValueError("Unsupported job context")
    for cartons, skus, crew, special in cases:
        if (type(cartons) is not int or type(skus) is not int or type(crew) is not int
                or type(special) is not bool or not 1 <= cartons <= 100000
                or not 1 <= skus <= min(cartons, 1000) or not 1 <= crew <= 64):
            raise ValueError("Workload exceeds synthetic qualification bounds")
    source = pinned_bytes(root / "maxwell_toolkit/estimator.py", ESTIMATOR_BLOB)
    policy_bytes = pinned_bytes(root / "config/demo_policy.json", POLICY_BLOB)
    name = "_orqevia_pinned_maxwell_qualification"
    if name in sys.modules:
        raise RuntimeError("Qualification module already present")
    module = ModuleType(name)
    sys.modules[name] = module
    try:
        # Execute the verified bytes, not a subsequent file read or ambient import.
        exec(compile(source, "<pinned-maxwell-estimator>", "exec"), module.__dict__)
        policy = module.EstimatorPolicy.from_mapping(json.loads(policy_bytes))
        rows = []
        for cartons, skus, crew, special in cases:
            request = module.QuoteRequest(operation, container_size, cartons, skus, crew, special)
            estimate = module.estimate_quote(request, policy)
            expected = independent_workload(cartons, skus, crew, special)
            if any(getattr(estimate, k) != v for k, v in expected.items()):
                raise ValueError("Independent workload comparison failed")
            rows.append(
                {
                    "cartons": cartons,
                    "skus": skus,
                    "crew": crew,
                    "special_handling": special,
                    **{k: str(v) for k, v in expected.items()},
                }
            )
    finally:
        del sys.modules[name]
    with tempfile.TemporaryDirectory(prefix="orqevia-maxwell-") as directory:
        ledger = EvidenceLedger(Path(directory) / "qualification.sqlite3")
        with action(
            ledger,
            namespace=NAMESPACE,
            objective="Synthetic Maxwell workload parity",
            actor={"type": "LOCAL_DEMO", "id": "maxwell-qualification"},
            authority={"scope": "synthetic.calculate", "source": "local-demo-only"},
            idempotency_key="maxwell:create",
        ) as item:
            item.invoke(tool_ref="pinned-maxwell-workload:v1", idempotency_key="maxwell:invoke")
            ref = item.observe(
                "synthetic-parity", {"revision": REVISION, "rows": rows, "operation": operation, "container_size": container_size}, idempotency_key="maxwell:observation"
            )
            item.claim(
                "Pinned workload matches independent rational calculation",
                state="CALCULATED",
                evidence_refs=[ref],
                idempotency_key="maxwell:claim",
            )
            item.verify("PARTIAL", [ref], idempotency_key="maxwell:verify")
            receipt = item.receipt()
            if (
                validate_receipt(receipt)["verdict"] != "VALID"
                or ledger.verify_chain(item.action_id, namespace=NAMESPACE)["verdict"] != "VALID"
            ):
                raise ValueError("Qualification receipt integrity failed")
    return {
        "status": "SYNTHETIC_PARITY",
        "revision": REVISION,
        "rows": rows,
        "receipt": receipt,
        "execution_authorized": False,
        "model_invoked": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path, help="Trusted disposable pinned Maxwell checkout")
    result = qualify(parser.parse_args().checkout)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
