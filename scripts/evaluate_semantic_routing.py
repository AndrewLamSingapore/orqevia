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


# First-party contrast fixtures frozen before the cue revision; not a blind holdout.
CONTRAST_CASES = (
    ("d1", "From the stated premises, derive the logically necessary conclusion.", ("deduction",)),
    ("d2", "Test whether the conclusion follows from an implication rule.", ("deduction",)),
    ("d3", "由已知命题推导必然结论。", ("deduction",)),
    ("i1", "Generalise across a representative set of trials.", ("induction",)),
    ("i2", "What recurring regularity is supported by repeated measurements?", ("induction",)),
    ("i3", "从多组实验结果概括共同规律。", ("induction",)),
    ("a1", "Which hypothesis best accounts for the unexplained outage?", ("abduction",)),
    ("a2", "Rank alternative explanations of the unexpected result.", ("abduction",)),
    ("a3", "为异常现象提出最合理的解释。", ("abduction",)),
    ("c1", "Would altering fertilizer affect the harvest?", ("causal",)),
    ("c2", "Trace the causal path from input to output through a mediator.", ("causal",)),
    ("c3", "检验提高光照是否引起水温上升。", ("causal",)),
    ("f1", "Project future demand for the next quarter.", ("forecast",)),
    ("f2", "Estimate the chances of rain tomorrow.", ("forecast",)),
    ("f3", "推测明年销量的增长趋势。", ("forecast",)),
    ("s1", "Compute the separation of two points in a plane.", ("spatial",)),
    ("s2", "Is the object inside a radius of six units?", ("spatial",)),
    ("s3", "计算两个地点之间的间距。", ("spatial",)),
    ("k1", "Find a feasible allocation within resource limits.", ("constraint",)),
    ("k2", "Assign the available workers to jobs without exceeding capacity.", ("constraint",)),
    ("k3", "在预算上限内求一个可行的资源配置。", ("constraint",)),
    ("p1", "Contrast the trade-offs between two alternatives.", ("comparison",)),
    ("p2", "Evaluate how closely the two feature sets resemble one another.", ("comparison",)),
    ("p3", "对照两种方法各自的优缺点。", ("comparison",)),
    ("r1", "Identify threats and ways to reduce harm.", ("risk",)),
    ("r2", "Assess vulnerabilities before choosing a protection measure.", ("risk",)),
    ("r3", "找出隐患并提出防范措施。", ("risk",)),
    ("t1", "Reconstruct the precedence of three incidents.", ("temporal",)),
    ("t2", "Sort the milestones from earliest to latest.", ("temporal",)),
    ("t3", "按事件发生的早晚列出顺序。", ("temporal",)),
    ("x1", "What outcome might have occurred in the absence of the policy?", ("counterfactual",)),
    ("x2", "Had the pump stayed on, how would the result differ?", ("counterfactual",)),
    ("x3", "若当初未关闭阀门，结局会如何？", ("counterfactual",)),
    ("m1", "Compare the alternatives and forecast next year's revenue.", ("comparison", "forecast")),
    ("m2", "Allocate shifts and assess the associated hazards.", ("constraint", "risk")),
    ("m3", "推断因果关系并评估风险。", ("causal", "risk")),
    ("m4", "Order events chronologically and identify the likely causes of the outages.", ("temporal", "abduction")),
    ("m5", "比较两种方法，再预测明年需求。", ("comparison", "forecast")),
    ("u1", "Save this draft as a text file.", ()),
    ("u2", "Please translate this sentence.", ()),
    ("u3", "Tell me a short joke about books.", ()),
    ("u4", "Open the map file in my workspace.", ()),
    ("u5", "Upload the sample image.", ()),
    ("u6", "Make a safe backup of the folder.", ()),
    ("u7", "The background has a striped pattern; use blue.", ()),
    ("u8", "你好，请把这段文字翻译成英文。", ()),
    ("u9", "List three names for a project.", ()),
    ("u10", "Send the draft to my private workspace.", ()),
)

# Follow-up failure boundaries after the initial inverted conditional miss.
FAILURE_BOUNDARY_CASES = (
    ("g1", "Had the staff arrived earlier, could the work have finished?", ("counterfactual",)),
    ("g2", "Had the switch remained open, might the light have stayed off?", ("counterfactual",)),
    ("g3", "The device had been idle; record the note.", ()),
    ("g4", "I had to check whether the owner would sign the form.", ()),
    ("g5", "Do not forecast demand; just translate the note.", ()),
    ("g6", "Do not compare the options; forecast demand.", ("forecast",)),
    ("g7", "Compare the options, but don't predict the result.", ("comparison",)),
    ("g8", "不要预测；请比较这两种方案。", ("comparison",)),
    ("g9", "不要比较；请翻译这句话。", ()),
    ("g10", "Do not change the source; determine the distance between points.", ("spatial",)),
    ("g11", "If the condition had not occurred, what would have changed?", ("counterfactual",)),
    ("g12", "Risk assessment and recovery planning.", ("risk",)),
)

# First-party structural boundary cases frozen before the quotation/clause fix.
CONTEXT_BOUNDARY_CASES = (
    ("q01", "Translate \"forecast demand\" into Chinese.", ()),
    ("q02", "Transcribe 'Bayes and risk' verbatim.", ()),
    ("q03", "Copy “compare A and B” to clipboard.", ()),
    ("q04", "请把“预测风险”翻译成英文。", ()),
    ("q05", "Quote “如果当时没有采取措施” exactly.", ()),
    ("q06", "Save the text \"causal; forecast\" as a note.", ()),
    ("q07", "Translate \"forecast demand\"; compare the two translations.", ("comparison",)),
    ("q08", "请翻译“比较风险”；再预测需求。", ("forecast",)),
    ("q09", "\"Do not compare\" is a phrase; transcribe it.", ()),
    ("q10", "Explain why the label \"forecast\" appears.", ("abduction",)),
    ("q11", "Compare the phrases \"risk\" and \"probability\".", ("comparison",)),
    ("q12", "Prove the claim “all A are B” from the stated premises.", ("deduction",)),
    ("q13", "Estimate the likelihood of “rain” tomorrow.", ("forecast",)),
    ("q14", "Assess risk, not predict the return.", ("risk",)),
    ("q15", "No need to forecast; compare the options.", ("comparison",)),
    ("q16", "Don't compare, just forecast demand.", ("forecast",)),
    ("q17", "请不要比较，却要预测。", ("forecast",)),
    ("q18", "请别预测，比较这两个方案。", ("comparison",)),
    ("q19", "不用预测，比较两种方案。", ("comparison",)),
    ("q20", "不要预测，但是请比较。", ("comparison",)),
    ("q21", "Open map; location is stored separately.", ()),
    ("q22", "Check the map. Location data is in another file.", ()),
    ("q23", "Explain why the fault happened, then calculate distance.", ("abduction", "spatial")),
    ("q24", "Had it rained, could the match have continued?", ("counterfactual",)),
    ("q25", "Had breakfast; would you send the receipt?", ()),
    ("q26", "If no A is B, prove that x is not B.", ("deduction",)),
    ("q27", "Assess risk and compare mitigation options.", ("risk", "comparison")),
    ("q28", "Translate 「风险与预测」 into English.", ()),
    ("q29", "Verify the logical claim without quoting “causal prediction”.", ("deduction",)),
    ("q30", "Forecast next year's sales.", ("forecast",)),
)

# Owner-supplied real-world challenge, followed by explicit composition and
# grammatical variants. These check routing only, not forecast accuracy.
JOB_MARKET_CASES = (
    ("j1", "Make a prediction on the job market in 2027.", ("forecast",)),
    ("j2", "Forecast the job market in 2027 by comparing plausible scenarios, identifying causal drivers, and assessing risks.", ("forecast", "comparison", "causal", "risk")),
    ("j3", "Forecast the job market in 2027; compare plausible scenarios, identify causal drivers, and assess uncertainty and risks.", ("forecast", "comparison", "causal", "risk")),
    ("j4", "Comparing wage outcomes, forecasting demand and mitigating workforce risks in 2027.", ("comparison", "forecast", "risk")),
    ("j5", "请预测2027年的就业市场，比较不同情景并评估风险。", ("forecast", "comparison", "risk")),
)

CORPORA = {"diagnostic": CASES, "contrast": CONTRAST_CASES,
           "failure_boundary": FAILURE_BOUNDARY_CASES, "context_boundary": CONTEXT_BOUNDARY_CASES,
           "job_market": JOB_MARKET_CASES}


def evaluate(classifier=None, *, limit: int | None = None, corpus: str = "diagnostic") -> dict:
    if corpus not in CORPORA:
        raise ValueError("unknown fixture corpus")
    cases = CORPORA[corpus]
    if limit is None:
        limit = len(cases)
    if type(limit) is not int or not 1 <= limit <= len(cases):
        raise ValueError("case limit outside fixture budget")
    rows = []
    for case_id, objective, expected in cases[:limit]:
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
        "corpus": corpus,
        "evaluation_scope": "synthetic_hand_labelled_fixtures",
        "lexical_exact_matches": lexical_correct,
        "lexical_exact_accuracy": lexical_correct / len(rows),
        "lexical_true_positive_labels": sum(len(set(row["lexical"]) & set(row["expected"])) for row in rows),
        "lexical_false_positive_labels": sum(len(set(row["lexical"]) - set(row["expected"])) for row in rows),
        "lexical_false_negative_labels": sum(len(set(row["expected"]) - set(row["lexical"])) for row in rows),
        "lexical_abstentions": sum(not row["lexical"] for row in rows),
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
    parser.add_argument("--corpus", choices=tuple(CORPORA), default="diagnostic")
    parser.add_argument("--limit", type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.limit <= len(CORPORA[args.corpus]):
        parser.error("--limit outside selected fixture budget")
    classifier = None
    if args.live_local:
        from app.local_inference_policy import validate_local_runtime
        from app.model_gateway import ModelGateway

        gateway = ModelGateway()
        validate_local_runtime(gateway.ollama_url, (gateway.local_fast,))
        classifier = LocalSemanticClassifier(gateway)
    print(json.dumps(evaluate(classifier, limit=args.limit, corpus=args.corpus), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
