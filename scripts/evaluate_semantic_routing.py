"""Bounded synthetic routing diagnostics; not a promotion or production certificate."""

from __future__ import annotations

import argparse
import json
import time

from app.hyper_inference.router import _TASK_CAPABILITIES, classify_tasks
from app.hyper_inference.semantic_classification import LocalSemanticClassifier

# Hand-labelled public fixtures, not an independently curated held-out dataset.
CASES = (
    ("en-01", "If every A is B and x is A, establish whether x is B.", ("deduction",)),
    ("en-02", "Infer a population tendency from repeated observations.", ("induction",)),
    ("en-03", "Find the most plausible explanation for these symptoms.", ("abduction",)),
    ("en-04", "Determine whether changing X produces a change in Y.", ("causal",)),
    ("en-05", "Estimate the likelihood of next month's demand.", ("forecast",)),
    ("en-06", "Determine whether the two points lie within the same circle.", ("spatial",)),
    ("en-07", "Allocate shifts subject to staffing and availability requirements.", ("constraint",)),
    ("en-08", "Assess the similarities and differences between the two designs.", ("comparison",)),
    ("en-09", "Identify possible hazards and mitigation measures.", ("risk",)),
    ("en-10", "Put the events in chronological order.", ("temporal",)),
    ("en-11", "Determine what would have happened had the intervention been absent.", ("counterfactual",)),
    ("zh-01", "根据前提判断结论是否必然成立。", ("deduction",)),
    ("zh-02", "根据多次观测归纳普遍规律。", ("induction",)),
    ("zh-03", "寻找最能解释现有症状的假设。", ("abduction",)),
    ("zh-04", "判断改变温度是否会导致产量变化。", ("causal",)),
    ("zh-05", "估计下个月需求增长的可能性。", ("forecast",)),
    ("zh-06", "判断两个坐标点是否在同一个圆内。", ("spatial",)),
    ("zh-07", "在人员可用性限制下安排班次。", ("constraint",)),
    ("zh-08", "分析两个设计方案的异同。", ("comparison",)),
    ("zh-09", "识别潜在危险以及缓解措施。", ("risk",)),
    ("zh-10", "按发生先后排列这些事件。", ("temporal",)),
    ("zh-11", "如果当时没有采取措施，结果会怎样？", ("counterfactual",)),
    ("multi-01", "Compare designs and estimate the likelihood of each failing.", ("comparison", "forecast", "risk")),
    ("unknown-01", "Hello, thank you.", ()),
)


def evaluate(classifier=None, *, limit: int = len(CASES)) -> dict:
    if type(limit) is not int or not 1 <= limit <= len(CASES):
        raise ValueError("case limit outside fixture budget")
    rows = []
    for case_id, objective, expected in CASES[:limit]:
        baseline = sorted(set(classify_tasks(objective)) - {"unknown"})
        row = {"id": case_id, "expected": sorted(expected), "lexical": baseline}
        if classifier is not None:
            started = time.monotonic()
            proposal = classifier.classify(objective, allowed_labels=tuple(_TASK_CAPABILITIES), task_id=case_id)
            row.update(
                semantic=sorted(proposal["labels"]),
                semantic_status=proposal["status"],
                semantic_reason=proposal["reason"],
                latency_ms=round((time.monotonic() - started) * 1000, 3),
            )
        rows.append(row)
    lexical_correct = sum(row["lexical"] == row["expected"] for row in rows)
    report = {
        "schema": "semantic_routing_diagnostics.v1",
        "sample_count": len(rows),
        "evaluation_scope": "synthetic_hand_labelled_fixtures",
        "lexical_exact_matches": lexical_correct,
        "lexical_exact_accuracy": lexical_correct / len(rows),
        "semantic": None,
        "production_quality_validated": False,
        "promotion_authorized": False,
        "rows": rows,
    }
    if classifier is not None:
        classified = [row for row in rows if row["semantic_status"] == "classified"]
        # Transport/schema failures never receive correctness credit, including unknown cases.
        valid = [row for row in rows if row["semantic_reason"] == "model_proposal_only"]
        exact = sum(row["semantic"] == row["expected"] for row in valid)
        report["semantic"] = {
            "exact_matches": exact,
            "exact_accuracy": exact / len(rows),
            "classified_count": len(classified),
            "abstention_count": len(rows) - len(classified),
            "invalid_or_failed_count": len(rows) - len(valid),
            "max_observed_latency_ms": max(row["latency_ms"] for row in rows),
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live-local", action="store_true", help="Explicitly authorize bounded local fixture inference"
    )
    parser.add_argument("--limit", type=int, default=4, choices=range(1, len(CASES) + 1))
    args = parser.parse_args()
    classifier = None
    if args.live_local:
        from app.local_inference_policy import validate_local_runtime
        from app.model_gateway import ModelGateway

        gateway = ModelGateway()
        validate_local_runtime(gateway.ollama_url, (gateway.local_fast,))
        classifier = LocalSemanticClassifier(gateway)
    print(json.dumps(evaluate(classifier, limit=args.limit), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
