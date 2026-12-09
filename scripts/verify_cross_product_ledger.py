"""Join independently verified synthetic product artifacts in the existing ledger.

Run only after the existing product-specific verifiers succeed in isolated CI.
This is evidence ingestion acceptance, not live dispatch or authentication.
"""

import copy
import hashlib
import json
import sys
import tempfile
from pathlib import Path

from app.evidence_product import EvidenceLedger, action, validate_receipt

PRODUCTS = (
    ("maxwell", "9c60b839cabdd2a704a27c5a850a8a4755affe43", "maxwell.synthetic-workload.v1"),
    ("velyqua", "3031bffe5ee6f5eaf62c377a99dd7273962c932e", "velyqua.synthetic-acquisition.v1"),
    ("portal", "2028d3ecdd9e88bdf2d980618328f57d37de0bc0", "portal-artifact-snapshot-v1"),
    ("living-worlds", "09bc5817466e5ea686f722c39a243939a40b11a1", "living-worlds.synthetic-simulation.v1"),
    ("genesis", "77391d290e9d0b5f1391a483af91bbe43ffd539c", "genesis.synthetic-experiment.v1"),
)


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def record(ledger, product, revision, schema, root):
    raw = (root / "artifact.json").read_bytes()
    payload = json.loads(raw)
    fields = json.loads((root / "receipt.json").read_bytes())["fields"]
    if product == "portal":
        check(isinstance(payload, dict) and payload.get("schema_version") == schema, "wrong Portal snapshot")
        check(payload.get("qualification_status") == "CONCEPTUAL-INFERENCE", "promoted Portal qualification")
        check(
            payload.get("uncertainty_labels") == ["CONCEPTUAL-INFERENCE", "EXPLORING", "AI-GENERATED-HYPOTHESIS"],
            "missing Portal uncertainty labels",
        )
    else:
        check(isinstance(payload, list) and bool(payload) and payload[0] == schema, "wrong product artifact")
    check(isinstance(fields, list) and len(fields) == 6, "wrong receipt fields")
    check(fields[0] == f"orqevia.{product}.synthetic-receipt.v1", "wrong product receipt")
    check(fields[2] == "SYNTHETIC_ONLY" and fields[4] == revision, "scope or revision mismatch")
    check(fields[5] == hashlib.sha256(raw).hexdigest(), "artifact digest mismatch")
    namespace = f"synthetic.integration.{product}"
    key = f"{product}:fixed-fixture"
    kwargs = {
        "namespace": namespace,
        "objective": "Record independently checked synthetic product artifact",
        "actor": {"type": "LOCAL_DEMO", "id": "cross-product-acceptance"},
        "authority": {"scope": "synthetic.read-only", "source": "disposable-ci-only"},
        "idempotency_key": key + ":create",
    }
    with action(ledger, **kwargs) as item:
        item.invoke(tool_ref=schema, idempotency_key=key + ":invoke")
        ref = item.attach(root / "artifact.json", artifact_id=key + ":artifact", idempotency_key=key + ":attach")
        provenance = item.observe(
            "independent-synthetic-fixture",
            {"product": product, "source_revision": revision, "scope": fields[3], "sha256": fields[5]},
            idempotency_key=key + ":provenance",
        )
        item.claim(
            "Synthetic source artifact recorded",
            state="SOURCE_SUPPORTED",
            evidence_refs=[ref, provenance],
            idempotency_key=key + ":claim",
        )
        item.verify("PARTIAL", [ref, provenance], idempotency_key=key + ":verify")
        receipt = item.receipt()
        check(validate_receipt(receipt, artifact_bytes={ref: raw})["verdict"] == "VALID", "receipt invalid")
        check(
            validate_receipt(receipt, artifact_bytes={ref: raw + b"!"})["verdict"] == "INVALID",
            "changed artifact accepted",
        )
        changed = copy.deepcopy(receipt)
        changed["envelope"]["authority"]["scope"] = "production"
        check(validate_receipt(changed, artifact_bytes={ref: raw})["verdict"] == "INVALID", "changed receipt accepted")
        check(
            receipt["signature"] is None and receipt["envelope"]["verification"]["state"] == "PARTIAL",
            "overstated verification",
        )
        check(receipt["envelope"]["status"] == "COMPLETED", "missing terminal state")
        check(ledger.verify_chain(item.action_id, namespace=namespace)["verdict"] == "VALID", "chain invalid")
        count = len(ledger.events(item.action_id, namespace=namespace))
        action_id = item.action_id
    with action(ledger, **kwargs) as repeated:
        check(repeated.action_id == action_id, "duplicate ledger action")
        check(len(ledger.events(action_id, namespace=namespace)) == count, "duplicate ledger event")
    return namespace, action_id


def main():
    if len(sys.argv) != len(PRODUCTS) + 1:
        raise SystemExit("Specify five independently verified artifact directories in PRODUCTS order")
    with tempfile.TemporaryDirectory(prefix="cross-product-ledger-") as root:
        ledger = EvidenceLedger(Path(root) / "evidence.sqlite3")
        records = [record(ledger, *spec, Path(folder)) for spec, folder in zip(PRODUCTS, sys.argv[1:], strict=True)]
        for namespace, action_id in records:
            check(len(ledger.query(namespace=namespace)) == 1, "unexpected namespace records")
            for other_namespace, _ in records:
                if other_namespace == namespace:
                    continue
                try:
                    ledger.get(action_id, namespace=other_namespace)
                except KeyError:
                    pass
                else:
                    raise AssertionError("cross-namespace read accepted")
        print(
            "PASS: five synthetic artifacts, digest and receipt tamper rejection, "
            "ledger integrity, creation idempotency, namespace isolation; "
            "no live dispatch, trusted signer, or production authority"
        )


if __name__ == "__main__":
    main()
