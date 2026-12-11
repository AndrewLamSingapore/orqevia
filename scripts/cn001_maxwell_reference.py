"""CN-001 synthetic offline Maxwell workload reference; not an enterprise service.

Run with a separately reviewed Maxwell checkout on PYTHONPATH. Only synthetic
workload inputs are permitted; no network, model, pricing output or real records.
"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
from pathlib import Path

from app.evidence_product import EvidenceLedger, action, validate_receipt

MAX_REQUEST_BYTES = 2048
MAXWELL_REVISION = "37363050ad74db0e2b6929efc45291bfb04bb084"
FIELDS = {"operation", "container_size", "cartons", "skus", "crew_size", "special_handling"}
NAMESPACE = "synthetic.cn001.maxwell"
# Reviewed public teaching policy at MAXWELL_REVISION; not a real rate card.
DEMO_POLICY = {
    "cartons_per_worker_hour": "70",
    "base_worker_hours": "0.75",
    "per_additional_sku_factor": "0.01",
    "special_handling_multiplier": "1.25",
    "hourly_rate_sgd": "18.00",
    "mobilisation_fee_sgd": "120.00",
    "billing_increment_hours": "0.5",
    "markup_percent": "20",
}
INVALID = {"status": "rejected", "message": "Invalid synthetic request / 无效的模拟请求"}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def parse_request(raw: bytes) -> dict:
    if not isinstance(raw, bytes) or len(raw) > MAX_REQUEST_BYTES:
        raise ValueError("invalid request size")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_object)
    except (ValueError, RecursionError) as exc:
        raise ValueError("invalid JSON") from exc
    if not isinstance(data, dict) or set(data) != FIELDS:
        raise ValueError("invalid request fields")
    if not isinstance(data["operation"], str) or data["operation"] not in ("stuff", "unstuff"):
        raise ValueError("invalid operation")
    if not isinstance(data["container_size"], str) or data["container_size"] not in ("20ft", "40ft"):
        raise ValueError("invalid container")
    for key, maximum in (("cartons", 100000), ("skus", 10000), ("crew_size", 64)):
        if type(data[key]) is not int or not 1 <= data[key] <= maximum:
            raise ValueError("invalid numeric field")
    if data["skus"] > data["cartons"] or type(data["special_handling"]) is not bool:
        raise ValueError("invalid workload")
    return data


def execute(raw: bytes) -> dict:
    inputs = parse_request(raw)
    # This is an operator-staged source dependency, not a caller-selected module.
    from maxwell_toolkit.estimator import EstimatorPolicy, QuoteRequest, estimate_quote

    estimate = estimate_quote(QuoteRequest(**inputs), EstimatorPolicy.from_mapping(DEMO_POLICY))
    result = {
        **inputs,
        "estimated_worker_hours": str(estimate.estimated_worker_hours),
        "planned_hours_per_worker": str(estimate.planned_hours_per_worker),
        "billable_worker_hours": str(estimate.billable_worker_hours),
    }
    with tempfile.TemporaryDirectory(prefix="orqevia-cn001-") as root:
        ledger = EvidenceLedger(Path(root) / "synthetic.sqlite3")
        with action(
            ledger,
            namespace=NAMESPACE,
            objective="Synthetic container workload / 模拟集装箱作业量",
            actor={"type": "LOCAL_DEMO", "id": "cn001-reference"},
            authority={"scope": "synthetic.calculate", "source": "local-demo-only"},
            idempotency_key="cn001:create",
        ) as item:
            item.invoke(tool_ref="maxwell:estimate_quote:workload-only", idempotency_key="cn001:invoke")
            ref = item.observe("synthetic-workload", result, idempotency_key="cn001:observation")
            item.claim(
                "Illustrative workload calculated / 示例作业量已计算",
                state="CALCULATED",
                evidence_refs=[ref],
                idempotency_key="cn001:claim",
            )
            item.verify("PARTIAL", [ref], idempotency_key="cn001:verify")
            receipt = item.receipt()
            tampered = copy.deepcopy(receipt)
            tampered["envelope"]["observations"][0]["value"]["cartons"] += 1
            checks = {
                "receipt": validate_receipt(receipt),
                "ledger": ledger.verify_chain(item.action_id, namespace=NAMESPACE),
                "tampered": validate_receipt(tampered),
            }
            if (checks["receipt"]["verdict"], checks["ledger"]["verdict"], checks["tampered"]["verdict"]) != (
                "VALID",
                "VALID",
                "INVALID",
            ):
                raise RuntimeError("integrity qualification failed")
            return {
                "status": "synthetic_demo_only",
                "message": "Illustrative workload, not a quotation / 示例作业量，非商业报价",
                "expected_maxwell_revision": MAXWELL_REVISION,
                "result": result,
                "receipt": receipt,
                "checks": checks,
                "limitations": "Unsigned PARTIAL receipt; artifact provenance and OS isolation require separate verification.",
            }


def main() -> int:
    try:
        result = execute(sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1))
    except ValueError:
        print(json.dumps(INVALID, ensure_ascii=False))
        return 2
    except Exception:
        # Avoid exposing exception details, paths or configuration to callers.
        print(json.dumps({"status": "failed", "message": "Qualification failed / 验证失败"}, ensure_ascii=False))
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
