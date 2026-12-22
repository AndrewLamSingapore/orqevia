"""Adaptive inference router.

Implements the ten-step ORQEVIA routing contract: classify the task, identify
required reasoning capabilities, retrieve relevant evidence, select inference
channels, allocate bounded parallel execution, invoke authorized models and
tools, detect contradictory results, request additional evidence when
necessary, apply independent verification, and produce a traceable result.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .channels import CHANNEL_SPECS, ChannelResult, run_channel
from .constraint_contract import validate_integer_problem, validate_assignment
from .engines import ENGINE_SPECS, InferenceEngineRegistry
from .matrices import CapabilityMatrix, VectorStore
from .proxies import ModelProxyRegistry, ProxyError, ToolProxyRegistry
from .semantic_classification import LocalSemanticClassifier


AGENT_REGISTRY_PATH = Path(__file__).resolve().parent.parent.parent / "config" / "agent_registry.json"


@dataclass(frozen=True)
class RouterResult:
    trace_id: str
    objective: str
    task_class: str
    required_capabilities: tuple[str, ...]
    evidence_retrieved: int
    channels_selected: tuple[str, ...]
    channel_results: tuple[dict[str, Any], ...]
    contradictions: tuple[str, ...]
    evidence_requests: tuple[str, ...]
    verification: dict[str, Any]
    escalation: dict[str, Any]
    conclusion: dict[str, Any]
    receipts: tuple[dict[str, Any], ...] = ()
    executed_external_action: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


# Explicit task-family cues: advisory lexical evidence, not inferred intent.
# Avoid ambiguous stand-alone content nouns (sample, pattern, map, safe).
_TASK_KEYWORDS: dict[str, tuple[str, ...]] = {
    "deduction": ("deduce", "deductive", "prove", "proof", "if then", "if every", "if all",
                  "syllogism", "logic", "logical", "premise", "premises", "entailment", "implication",
                  "necessarily follows", "derive the conclusion", "logical conclusion"),
    "induction": ("induce", "inductive", "generalize", "generalise", "generalization",
                  "representative sample", "sample evidence", "population tendency", "population trend",
                  "repeated observations", "repeated measurements", "recurring regularity",
                  "recurring pattern", "general pattern"),
    "abduction": ("explain", "explanation", "explanations", "diagnose", "diagnosis", "root cause",
                  "why", "hypothesis", "hypotheses", "accounts for", "account for",
                  "likely cause", "likely causes"),
    "causal": ("causal", "causation", "cause and effect", "cause of a change",
               "causes a change", "produces a change", "leads to", "affect", "affects",
               "influence", "influences", "due to", "intervention effect"),
    "forecast": ("forecast", "predict", "prediction", "probability", "bayes", "likelihood",
                 "chances", "project future", "projected demand", "future trend"),
    "spatial": ("near", "distance", "contained", "containment", "spatial", "coordinates",
                "coordinate", "circle", "radius", "separation of", "map location", "map coordinates"),
    "constraint": ("constraint", "constraints", "schedule", "scheduling", "assign", "assignment",
                   "satisfy", "allocate", "allocation", "subject to", "feasible arrangement",
                   "resource limits", "capacity constraint"),
    "comparison": ("compare", "comparison", "analogy", "similar", "similarity", "similarities",
                   "differences", "contrast", "resemble", "trade offs"),
    "risk": ("risk", "risks", "failure", "failures", "failing", "recover", "hazard", "hazards",
             "mitigation", "mitigate", "threat", "threats", "vulnerability", "vulnerabilities",
             "reduce harm"),
}

_TASK_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "deduction": ("logical_validity", "rule_application"),
    "induction": ("generalization", "sample_evidence"),
    "abduction": ("best_explanation", "hypothesis_ranking"),
    "causal": ("causal_consistency", "path_reasoning"),
    "forecast": ("belief_update", "distribution"),
    "spatial": ("distance", "containment"),
    "constraint": ("constraint_satisfaction", "unsat_detection"),
    "comparison": ("similarity", "structure_mapping"),
    "risk": ("uncertainty_governance", "strategy_selection"),
}


_TASK_CHINESE: dict[str, tuple[str, ...]] = {
    "deduction": ("演绎", "证明", "逻辑推理", "前提", "必然成立", "必然结论", "命题推导"),
    "induction": ("归纳", "样本", "概括", "普遍规律", "共同规律", "重复观测", "多组实验"),
    "abduction": ("诊断", "根本原因", "最佳解释", "合理的解释", "解释", "解释假设"),
    "causal": ("因果", "导致", "引起", "造成", "因果关系"),
    "forecast": ("预测", "概率", "贝叶斯", "可能性", "推测", "未来趋势"),
    "spatial": ("距离", "空间", "地图位置", "坐标", "圆内", "半径", "间距"),
    "constraint": ("约束", "排程", "分配", "排班", "安排班次", "可行方案", "资源配置", "预算上限"),
    "comparison": ("比较", "类比", "相似", "异同", "差异", "对照", "优缺点"),
    "risk": ("风险", "故障", "恢复", "危险", "缓解", "隐患", "防范", "失效"),
    "temporal": ("时间顺序", "时间线", "时序", "发生先后", "发生顺序", "发生的早晚"),
    "counterfactual": ("反事实", "假如", "如果当时", "若当初", "要是没有"),
}

_TASK_KEYWORDS.update({
    "temporal": ("timeline", "chronology", "chronological", "chronologically", "temporal",
                 "sequence of events", "precedence", "earliest to latest", "order of events"),
    "counterfactual": ("counterfactual", "what if", "would have", "might have occurred",
                       "in the absence of", "otherwise would"),
})
_TASK_CAPABILITIES.update({
    "temporal": ("ordering", "interval_consistency"),
    "counterfactual": ("minimal_edit", "intervention"),
})


# Normalize only common inflections of existing action verbs. Do not stem
# arbitrary nouns or collapse already registered lexical cues; the latter
# would change existing scores. This stays a bounded advisory grammar.
_ACTION_CUES = (
    "deduce", "prove", "induce", "generalize", "generalise", "explain", "diagnose",
    "affect", "influence", "forecast", "predict", "assign", "allocate", "schedule",
    "satisfy", "compare", "contrast", "resemble", "recover", "mitigate",
)
_REGISTERED_ENGLISH_CUES = frozenset(term for terms in _TASK_KEYWORDS.values() for term in terms)
_INFLECTED_CUES = {}
for _verb in _ACTION_CUES:
    if _verb.endswith("e"):
        _forms = (_verb + "s", _verb + "d", _verb[:-1] + "ing")
    elif _verb.endswith("y"):
        _forms = (_verb[:-1] + "ies", _verb[:-1] + "ied", _verb + "ing")
    else:
        _forms = (_verb + "s", _verb + "ed", _verb + "ing")
    for _form in _forms:
        if _form not in _REGISTERED_ENGLISH_CUES:
            _INFLECTED_CUES[_form] = _verb


# Quoted text is data, not an independently requested capability. Keep
# explicit reasoning directives outside quotes; a quoted-only objective
# abstains. This is a lexical boundary for balanced single-line quotations.
_QUOTED_ROUTING_TEXT = re.compile(
    r'"[^"\n]*"|“[^”\n]*”|‘[^’\n]*’|「[^」\n]*」|『[^』\n]*』'
    r"|(?<!\w)'[^\n]*?'(?!\w)"
)
_CLAUSE_BOUNDARY = re.compile(r"[;,.!?。；，！？]+|\bbut\b|但是|而是")
_NEGATED_CLAUSE = re.compile(
    r"^\s*(?:(?:please\s+)?(?:do not|don['’]t|no need to)\b"
    r"|not\s+(?:compare|forecast|predict|assess|prove|diagnose|allocate|explain)\b"
    r"|(?:请)?(?:不要|无需|不必|不用|别))"
)
# Require an inverted conditional and modal in the same sentence-like
# segment. A separate sentence beginning "would" is not a conditional.
_INVERTED_CONDITIONAL = re.compile(
    r"(?:^|[;.!?。；！？])\s*had\b[^;.!?。；！？]*\b(?:would|could|might)\b"
)


def classify_tasks(objective: str) -> tuple[str, ...]:
    """Return multilingual advisory cues, not verified natural-language intent."""
    text = unicodedata.normalize("NFKC", objective).casefold()
    text = _QUOTED_ROUTING_TEXT.sub(";", text)
    # Keep boundaries instead of synthesizing phrases across unrelated clauses.
    positive = [part for part in _CLAUSE_BOUNDARY.split(text) if not _NEGATED_CLAUSE.match(part)]
    chinese_text = " ".join(positive)
    tokens = " " + " | ".join(
        " ".join(_INFLECTED_CUES.get(word, word) for word in re.findall(r"[a-z0-9]+", part))
        for part in positive
    ) + " "
    inverted = bool(_INVERTED_CONDITIONAL.search(text))
    scores = {}
    for task_class, keywords in _TASK_KEYWORDS.items():
        english = sum(f" {term} " in tokens for term in keywords)
        chinese = sum(term in chinese_text for term in _TASK_CHINESE.get(task_class, ()))
        if task_class == "counterfactual" and inverted:
            english += 1
        if english or chinese:
            scores[task_class] = english + chinese
    return tuple(sorted(scores, key=lambda key: -scores[key])) or ("unknown",)


def classify_task(objective: str) -> str:
    return classify_tasks(objective)[0]


def _load_agent_registry(path: Path | None = None) -> dict[str, Any]:
    registry_path = path or AGENT_REGISTRY_PATH
    try:
        raw = registry_path.read_bytes()
    except OSError as exc:
        raise FileNotFoundError(f"agent registry unavailable: {registry_path}") from exc
    data = json.loads(raw)
    agents = data.get("agents")
    if not isinstance(agents, list) or not agents:
        raise ValueError("agent registry has no agents")
    return data


def build_capability_matrix(registry: dict[str, Any] | None = None) -> CapabilityMatrix:
    """Project the authoritative agent registry into a capability matrix."""
    data = registry or _load_agent_registry()
    matrix = CapabilityMatrix()
    role_capabilities = {
        "Strategic reasoning owner": {"logical_validity", "strategy_selection"},
        "Objective-to-task decomposition; Milestone and dependency planning": {"logical_validity", "constraint_satisfaction"},
        "Option evaluation; Structured comparison": {"similarity", "structure_mapping"},
        "Portfolio prioritization; Resource optimization": {"constraint_satisfaction", "strategy_selection"},
        "Research direction": {"generalization", "sample_evidence"},
        "Evidence discovery": {"generalization", "sample_evidence"},
        "Knowledge organization": {"similarity", "structure_mapping"},
        "Data and analytics coordination": {"distribution", "sample_evidence"},
        "KPI definition; Descriptive/diagnostic analysis": {"generalization", "best_explanation"},
        "Forecasting": {"belief_update", "distribution"},
        "Data quality checks": {"sample_evidence", "constraint_satisfaction"},
        "Technical execution ownership": {"constraint_satisfaction", "rule_application"},
        "System architecture design": {"structure_mapping", "constraint_satisfaction"},
        "Design-to-code conversion": {"rule_application", "constraint_satisfaction"},
        "Functional testing; Compliance verification": {"logical_validity", "constraint_satisfaction"},
        "Operational resilience evaluation": {"uncertainty_governance", "strategy_selection"},
        "Economic analysis ownership; Market and pricing analysis": {"distribution", "belief_update"},
        "Cost analysis; Value/ROI evaluation": {"distribution", "belief_update"},
        "Quality governance ownership; Independent review": {"uncertainty_governance", "logical_validity"},
        "Risk identification": {"uncertainty_governance", "best_explanation"},
        "Release readiness gate": {"constraint_satisfaction", "uncertainty_governance"},
    }
    for agent in data["agents"]:
        agent_id = agent.get("agent_id") or agent.get("id") or agent.get("immutable_id")
        role = agent.get("role", "")
        if not agent_id:
            continue
        capabilities = role_capabilities.get(role, set())
        matrix.add(agent_id, capabilities, authority="advisory")
    return matrix


class AdaptiveInferenceRouter:
    """Ten-step adaptive router with bounded parallelism and traceability."""

    def __init__(self, *, capability_matrix: CapabilityMatrix | None = None,
                 vector_store: VectorStore | None = None,
                 model_proxy: ModelProxyRegistry | None = None,
                 tool_proxy: ToolProxyRegistry | None = None,
                 max_parallel: int = 4,
                 semantic_classifier: LocalSemanticClassifier | None = None,
                 simulate_proxies: bool = False) -> None:
        self.capability_matrix = capability_matrix or build_capability_matrix()
        self.vector_store = vector_store or VectorStore()
        self.model_proxy = model_proxy or ModelProxyRegistry()
        self.tool_proxy = tool_proxy or ToolProxyRegistry()
        if type(max_parallel) is not int or not 1 <= max_parallel <= 8:
            raise ValueError("max_parallel must be in [1,8]")
        self.max_parallel = max_parallel
        self.semantic_classifier = semantic_classifier
        if type(simulate_proxies) is not bool:
            raise ValueError("simulate_proxies must be a boolean")
        self.simulate_proxies = simulate_proxies

    def solve_constraints(self, problem: dict[str, Any], *, task_id: str,
                          agent_permissions: set[str], gateway: Any = None,
                          max_nodes: int = 10000) -> dict[str, Any]:
        """Explicit bounded hybrid route; ordinary routing remains unchanged."""
        from .hybrid_constraints import solve

        return solve(problem, gateway=gateway, task_id=task_id,
                     agent_permissions=agent_permissions, max_nodes=max_nodes)

    def route(self, *, objective: str, agent_id: str,
              evidence: list[dict[str, Any]] | None = None,
              hypotheses: list[dict[str, Any]] | None = None,
              agent_permissions: set[str] | None = None,
              complexity: str = "low",
              constraint_problem: dict[str, Any] | None = None,
              candidate_assignment: dict[str, int] | None = None) -> RouterResult:
        if not isinstance(objective, str) or not objective.strip():
            raise ValueError("objective is required")
        if not isinstance(agent_id, str):
            raise ValueError("agent_id must be a string")
        agent_id = agent_id.strip()
        if not agent_id:
            raise ValueError("agent_id is required")
        if complexity not in {"low", "medium", "high", "critical"}:
            raise ValueError("unsupported complexity")
        if constraint_problem is not None:
            if evidence or hypotheses:
                raise ValueError("structured constraint mode does not accept evidence or hypotheses")
            return self._route_integer_constraints(objective, agent_id, complexity,
                                                   constraint_problem, candidate_assignment)
        if candidate_assignment is not None:
            raise ValueError("candidate_assignment requires constraint_problem")
        permissions = {"reason.advisory"} if agent_permissions is None else set(agent_permissions)
        trace_id = str(uuid.uuid4())
        trace: list[str] = []

        # 1. Classify the task.
        task_classes = classify_tasks(objective)
        task_class = task_classes[0]
        trace.append(f"classify={','.join(task_classes)}")
        semantic_shadow = None
        if self.semantic_classifier is not None and "reason.advisory" in permissions:
            semantic_shadow = self.semantic_classifier.classify(
                objective, allowed_labels=tuple(_TASK_CAPABILITIES), task_id=trace_id,
            )
            semantic_shadow["agrees_with_lexical"] = (
                semantic_shadow["status"] == "classified"
                and set(semantic_shadow["labels"]) == set(task_classes)
            )
            semantic_shadow["affects_routing"] = False

        # 2. Identify required reasoning capabilities.
        required_capabilities = tuple(dict.fromkeys(
            capability for label in task_classes
            for capability in _TASK_CAPABILITIES.get(label, ())
        ))
        trace.append(f"capabilities={','.join(required_capabilities)}")

        # 3. Retrieve relevant evidence.
        evidence_rows = list(evidence or [])
        if not evidence_rows and self.vector_store.vectors:
            # Reference vector keys have no qualified evidence binding.
            trace.append("retrieval=unqualified_vector_store_not_used")
        trace.append(f"evidence={len(evidence_rows)}")

        # 4. Select appropriate inference channels.
        channels = list(dict.fromkeys(
            channel for label in task_classes
            for channel in self._select_channels(label, complexity, hypotheses)
        ))
        trace.append(f"channels={','.join(channels)}")

        # 5. Allocate bounded parallel execution.
        selected = channels[: self.max_parallel]
        task = {
            "objective": objective,
            "task_class": task_class,
            "evidence": evidence_rows,
            "hypotheses": hypotheses or [],
            "observations": evidence_rows,
        }
        channel_results: list[ChannelResult] = []
        deferred = {"channel.independent-critique", "channel.verifier-guided"}
        generators = [channel_id for channel_id in selected if channel_id not in deferred]
        channel_results.extend(self._run_generators(generators, task))

        # 6. Optional research-only proxy simulation. Real inference and tool
        # execution remain with the canonical governed runtime.
        receipts: list[dict[str, Any]] = []
        if self.simulate_proxies and required_capabilities:
            try:
                route = self.model_proxy.route(
                    required_capabilities=set(required_capabilities),
                    agent_permissions=permissions,
                )
                receipts.append(self.model_proxy.invoke(
                    agent_id=agent_id, prompt=objective, route=route,
                    agent_permissions=permissions,
                ).as_dict())
            except ProxyError as exc:
                trace.append(f"model_denied={type(exc).__name__}")
            for tool_id in self.tool_proxy.discover(
                capabilities=set(required_capabilities), agent_permissions=permissions
            ):
                try:
                    receipts.append(self.tool_proxy.invoke(
                        agent_id=agent_id, tool_id=tool_id, params={"objective": objective},
                        agent_permissions=permissions,
                    ).as_dict())
                except ProxyError as exc:
                    trace.append(f"tool_denied={type(exc).__name__}")

        # 7. Freeze the candidate before review; review outputs cannot replace it.
        candidate = self._best_result(channel_results)
        candidate_confidence = self._best_confidence(channel_results)
        if "channel.independent-critique" in selected:
            critique_task = {**task, "candidate": candidate, "candidate_confidence": candidate_confidence}
            try:
                channel_results.append(run_channel("channel.independent-critique", critique_task))
            except Exception as exc:
                channel_results.append(ChannelResult("channel.independent-critique", False,
                                                     {"error": type(exc).__name__}, 0.0,
                                                     contradictions=("critique_failed",)))
        contradictions = self._detect_contradictions(channel_results)
        trace.append(f"contradictions={len(contradictions)}")

        # 8. Request additional evidence when necessary.
        evidence_requests: list[str] = []
        if contradictions:
            evidence_requests.append("discriminating evidence for contradictory results")
        if not evidence_rows:
            evidence_requests.append("grounding evidence for objective")
        if task_class == "unknown":
            evidence_requests.append("task capability classification evidence")
        elif len(task_classes) > 1:
            evidence_requests.append("confirm combined capability requirements")
        if complexity in {"high", "critical"}:
            evidence_requests.append("independent verification evidence")
        trace.append(f"evidence_requests={len(evidence_requests)}")

        # 9. Apply independent verification.
        verification_task = dict(task)
        verification_task["candidate"] = candidate
        try:
            verification_run = run_channel("channel.verifier-guided", verification_task)
        except Exception as exc:
            verification_run = ChannelResult("channel.verifier-guided", False,
                                             {"candidate_verified": False, "error": type(exc).__name__},
                                             0.0, contradictions=("verification_failed",))
        verification = verification_run.result
        verified = verification_run.ok and verification.get("candidate_verified") is True
        if "channel.verifier-guided" in selected:
            channel_results.append(verification_run)
        trace.append("candidate_verification=passed" if verified else "candidate_verification=not_established")
        trace.append("independent_verification=" + ("verified" if verified else "not_established"))
        if not verified and "independent verification evidence" not in evidence_requests:
            evidence_requests.append("independent verification evidence")

        # 10. Produce a traceable result.
        escalation = self._escalation(
            task_class=task_class, complexity=complexity,
            contradictions=contradictions, confidence=candidate_confidence,
        )
        if not verified:
            escalation["required"] = True
            escalation["channel"] = "owner_or_independent_review"
            escalation["reasons"].append("verification_not_established")
        if any(not result.ok for result in channel_results):
            escalation["required"] = True
            escalation["channel"] = "owner_or_independent_review"
            escalation["reasons"].append("channel_incomplete")
        if task_class == "unknown" or len(task_classes) > 1:
            escalation["required"] = True
            escalation["channel"] = "owner_or_independent_review"
            escalation["reasons"].append("unknown_task_class" if task_class == "unknown" else "multi_capability_task")
        conclusion = {
            "objective": objective,
            "agent_id": agent_id,
            "task_class": task_class,
            "task_classes": list(task_classes),
            "classification_method": "lexical_multilingual_v1",
            "best_result": candidate,
            "confidence": candidate_confidence,
            "confidence_kind": "heuristic_uncalibrated",
            "candidate_selection": "ordered_advisory_channels",
            "proxy_scope": "SYNTHETIC_RESEARCH_ONLY" if self.simulate_proxies else "NOT_EXECUTED",
            "verified": verified and not contradictions,
        }
        if semantic_shadow is not None:
            conclusion["semantic_shadow"] = semantic_shadow
        trace.append("result=traced")
        return RouterResult(
            trace_id=trace_id,
            objective=objective,
            task_class=task_class,
            required_capabilities=required_capabilities,
            evidence_retrieved=len(evidence_rows),
            channels_selected=tuple(selected),
            channel_results=tuple(result.as_dict() for result in channel_results),
            contradictions=tuple(contradictions),
            evidence_requests=tuple(evidence_requests),
            verification=verification,
            escalation=escalation,
            conclusion=conclusion,
            receipts=tuple(receipts),
        )

    @staticmethod
    def _route_integer_constraints(objective: str, agent_id: str, complexity: str,
                                   problem: dict[str, Any],
                                   assignment: dict[str, int] | None) -> RouterResult:
        # Explicit finite-integer contract; no semantic or external proxy dispatch.
        problem = validate_integer_problem(problem)
        if assignment is not None:
            assignment = validate_assignment(problem, assignment)
        task = {"constraint_problem": problem}
        results: list[ChannelResult] = []
        selected = []
        if assignment is None:
            direct = run_channel("channel.direct", task)
            selected.append(direct.channel_id)
            results.append(direct)
            assignment = direct.result.get("assignment")
        candidate = {"assignment": assignment} if assignment is not None else {}
        verification_run = run_channel("channel.verifier-guided", {**task, "candidate": candidate})
        selected.append(verification_run.channel_id)
        results.append(verification_run)
        verified = verification_run.ok and verification_run.result.get("candidate_verified") is True
        contradictions = list(verification_run.contradictions)
        high_complexity = complexity in {"high", "critical"}
        reasons = []
        if not verified:
            reasons.append("constraint_assignment_not_verified")
        if high_complexity:
            reasons.append(f"task_complexity={complexity}")
        return RouterResult(
            trace_id=str(uuid.uuid4()), objective=objective, task_class="constraint",
            required_capabilities=("constraint_satisfaction", "unsat_detection"),
            evidence_retrieved=0, channels_selected=tuple(selected),
            channel_results=tuple(result.as_dict() for result in results),
            contradictions=tuple(contradictions),
            evidence_requests=() if verified else ("valid assignment or additional constraint evidence",),
            verification=verification_run.result,
            escalation={"required": bool(reasons), "reasons": reasons,
                        "channel": "owner_or_independent_review" if reasons else "none"},
            conclusion={"objective": objective, "agent_id": agent_id, "task_class": "constraint",
                        "task_classes": ["constraint"], "classification_method": "explicit_typed_contract",
                        "best_result": candidate, "confidence": 0.0,
                        "confidence_kind": "not_applicable_formal_check",
                        "verified": verified, "verification_scope": "supplied_integer_constraints_only",
                        "external_truth_verified": False},
        )

    @staticmethod
    def _select_channels(task_class: str, complexity: str,
                         hypotheses: list[dict[str, Any]] | None) -> list[str]:
        channels = ["channel.direct"]
        if hypotheses:
            channels.append("channel.parallel-hypotheses")
        if task_class in {"abduction", "causal", "risk"}:
            channels.append("channel.retrieval-grounded")
        if complexity in {"medium", "high", "critical"}:
            channels.extend(["channel.independent-critique", "channel.multi-agent-debate"])
        if complexity in {"high", "critical"}:
            channels.append("channel.verifier-guided")
        return channels

    @staticmethod
    def _run_generators(generators: list[str], task: dict[str, Any]) -> list[ChannelResult]:
        """Avoid allocating a worker when there is no parallel work to perform.

        The built-in direct advisory channel is synchronous and has no provider
        or external tool access. Empty evidence ranking is also synchronous and
        has no useful parallel work. Preserve both results, ordering, individual
        failure containment and the separate mandatory verifier.
        """
        if not generators:
            return []
        results = []
        if generators == ["channel.direct"] or (
            generators == ["channel.direct", "channel.retrieval-grounded"]
            and not task.get("evidence") and not task.get("hypotheses")
        ):
            for channel_id in generators:
                try:
                    results.append(run_channel(channel_id, task))
                except Exception as exc:
                    results.append(ChannelResult(channel_id, False, {"error": type(exc).__name__}, 0.0))
            return results
        with ThreadPoolExecutor(max_workers=len(generators)) as pool:
            futures = {pool.submit(run_channel, channel_id, task): channel_id
                       for channel_id in generators}
            for future, channel_id in futures.items():
                try:
                    results.append(future.result())
                except Exception as exc:
                    results.append(ChannelResult(channel_id, False, {"error": type(exc).__name__}, 0.0))
        return results

    @staticmethod
    def _detect_contradictions(results: list[ChannelResult]) -> list[str]:
        contradictions: list[str] = []
        for result in results:
            contradictions.extend(result.contradictions)
        return sorted(set(contradictions))

    @staticmethod
    def _candidate(results: list[ChannelResult]) -> ChannelResult | None:
        non_candidates = {"channel.independent-critique", "channel.verifier-guided",
                          "channel.multi-agent-debate", "channel.retrieval-grounded",
                          "channel.simulation-driven", "channel.sequential-refinement"}
        # Use declared channel order, not incomparable heuristic scores.
        return next((result for result in results
                     if result.channel_id not in non_candidates
                     and result.ok and not result.contradictions and result.result
                     and not result.result.get("planning_only")
                     and not result.result.get("diagnostic_only")
                     and not result.result.get("synthetic_only")
                     and math.isfinite(result.confidence) and 0.0 < result.confidence <= 1.0), None)

    @staticmethod
    def _best_result(results: list[ChannelResult]) -> dict[str, Any]:
        candidate = AdaptiveInferenceRouter._candidate(results)
        return candidate.result if candidate is not None else {}

    @staticmethod
    def _best_confidence(results: list[ChannelResult]) -> float:
        candidate = AdaptiveInferenceRouter._candidate(results)
        return candidate.confidence if candidate is not None else 0.0

    @staticmethod
    def _escalation(*, task_class: str, complexity: str,
                    contradictions: list[str], confidence: float) -> dict[str, Any]:
        required = complexity in {"high", "critical"} or bool(contradictions) or confidence < 0.5
        reasons: list[str] = []
        if complexity in {"high", "critical"}:
            reasons.append(f"task_complexity={complexity}")
        if contradictions:
            reasons.append("contradictory_results")
        if confidence < 0.5:
            reasons.append("low_confidence")
        return {"required": required, "reasons": reasons,
                "channel": "owner_or_independent_review" if required else "none"}
