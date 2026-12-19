"""Inference engine registry and deterministic engine implementations.

Each engine exposes identity, version, capability tags and an evidence
contract, and returns an :class:`EngineResult` that is always advisory: it can
carry conclusions and confidence but never grants authority or triggers a
consequential tool.

Families that are implemented here use bounded deterministic solvers. Families
whose full guarantee would require a language model are still registered, but
their ``implementation_kind`` is ``language_model_bound`` and their
deterministic fallback is conservative rather than over-confident.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from typing import Any, Callable

from app.general_intelligence import deduce, summarize_induction
from app.observability import span


@dataclass(frozen=True)
class EngineResult:
    engine_id: str
    ok: bool
    conclusion: dict[str, Any]
    confidence: float
    evidence_ids: tuple[str, ...] = ()
    uncertainties: tuple[str, ...] = ()
    trace: tuple[str, ...] = ()
    grants_authority: bool = False

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _evidence_contract(inputs: tuple[str, ...], outputs: tuple[str, ...]) -> dict[str, Any]:
    return {"inputs": list(inputs), "outputs": list(outputs), "authority": "advisory_only"}


ENGINE_SPECS: dict[str, dict[str, Any]] = {
    "reasoning.deductive": {
        "name": "Deductive reasoning",
        "version": "1.0.0",
        "family": "deductive",
        "capabilities": ("logical_validity", "rule_application"),
        "implementation_kind": "deterministic",
        "evidence_contract": _evidence_contract(
            ("antecedent", "consequent", "antecedent_true", "consequent_true", "rule"),
            ("conclusion", "valid", "premise_verified"),
        ),
        "cost": 0.0001,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
    "reasoning.inductive": {
        "name": "Inductive reasoning",
        "version": "1.0.0",
        "family": "inductive",
        "capabilities": ("generalization", "sample_evidence"),
        "implementation_kind": "deterministic",
        "evidence_contract": _evidence_contract(
            ("proposition", "observations", "minimum"),
            ("hypothesis", "support", "counterexamples", "uncertainty"),
        ),
        "cost": 0.0001,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
    "reasoning.abductive": {
        "name": "Abductive reasoning",
        "version": "1.0.0",
        "family": "abductive",
        "capabilities": ("best_explanation", "hypothesis_ranking"),
        "implementation_kind": "deterministic",
        "evidence_contract": _evidence_contract(
            ("observations", "hypotheses"),
            ("best_explanation", "ranked_hypotheses"),
        ),
        "cost": 0.0002,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
    "reasoning.causal": {
        "name": "Causal reasoning",
        "version": "1.0.0",
        "family": "causal",
        "capabilities": ("causal_consistency", "path_reasoning"),
        "implementation_kind": "deterministic",
        "evidence_contract": _evidence_contract(
            ("model", "claim"),
            ("consistent", "relation", "path"),
        ),
        "cost": 0.0002,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
    "reasoning.bayesian": {
        "name": "Bayesian reasoning",
        "version": "2.0.0",
        "family": "bayesian",
        "capabilities": ("belief_update", "posterior"),
        "implementation_kind": "deterministic",
        "evidence_contract": _evidence_contract(
            ("prior", "likelihood_positive", "likelihood_negative", "evidence_observed"),
            ("posterior", "posterior_complement", "probability_kind", "confidence_kind"),
        ),
        "cost": 0.0001,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
    "reasoning.probabilistic": {
        "name": "Probabilistic reasoning",
        "version": "2.0.0",
        "family": "probabilistic",
        "capabilities": ("distribution", "summary_statistics"),
        "implementation_kind": "deterministic",
        "evidence_contract": _evidence_contract(
            ("values", "method"),
            ("mean", "variance", "entropy"),
        ),
        "cost": 0.0001,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
    "reasoning.analogical": {
        "name": "Analogical reasoning",
        "version": "1.0.0",
        "family": "analogical",
        "capabilities": ("similarity", "structure_mapping"),
        "implementation_kind": "deterministic_scoring",
        "evidence_contract": _evidence_contract(
            ("source", "target"),
            ("similarity", "shared_features"),
        ),
        "cost": 0.0001,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
    "reasoning.counterfactual": {
        "name": "Counterfactual reasoning",
        "version": "1.0.0",
        "family": "counterfactual",
        "capabilities": ("minimal_edit", "intervention"),
        "implementation_kind": "deterministic_scoring",
        "evidence_contract": _evidence_contract(
            ("world", "intervention", "query"),
            ("counterfactual_value", "minimal_edits"),
        ),
        "cost": 0.0002,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
    "reasoning.temporal": {
        "name": "Temporal reasoning",
        "version": "1.0.0",
        "family": "temporal",
        "capabilities": ("ordering", "interval_consistency"),
        "implementation_kind": "deterministic",
        "evidence_contract": _evidence_contract(
            ("events",),
            ("consistent", "violations"),
        ),
        "cost": 0.0001,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
    "reasoning.spatial": {
        "name": "Spatial reasoning",
        "version": "1.0.0",
        "family": "spatial",
        "capabilities": ("distance", "containment"),
        "implementation_kind": "deterministic",
        "evidence_contract": _evidence_contract(
            ("points", "relation"),
            ("satisfied", "distance"),
        ),
        "cost": 0.0001,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
    "reasoning.constraint": {
        "name": "Constraint-based reasoning",
        "version": "1.0.0",
        "family": "constraint",
        "capabilities": ("constraint_satisfaction", "unsat_detection"),
        "implementation_kind": "deterministic",
        "evidence_contract": _evidence_contract(
            ("variables", "domains", "constraints"),
            ("satisfiable", "assignment"),
        ),
        "cost": 0.0003,
        "latency_ms": 2,
        "permissions": ("reason.advisory",),
    },
    "reasoning.meta": {
        "name": "Meta-reasoning",
        "version": "1.0.0",
        "family": "meta",
        "capabilities": ("strategy_selection", "uncertainty_governance"),
        "implementation_kind": "deterministic",
        "evidence_contract": _evidence_contract(
            ("objective", "strategies"),
            ("selected_strategy", "alternatives"),
        ),
        "cost": 0.0002,
        "latency_ms": 1,
        "permissions": ("reason.advisory",),
    },
}


class InferenceEngineRegistry:
    """Versioned engine registry with identity/contract validation."""

    def __init__(self, specs: dict[str, dict[str, Any]] | None = None) -> None:
        self.specs = dict(specs or ENGINE_SPECS)
        self._validate()

    def _validate(self) -> None:
        if not self.specs:
            raise ValueError("engine registry cannot be empty")
        seen: set[str] = set()
        for engine_id, spec in self.specs.items():
            if engine_id in seen:
                raise ValueError(f"duplicate engine id: {engine_id}")
            seen.add(engine_id)
            required = {"name", "version", "family", "capabilities", "implementation_kind",
                        "evidence_contract", "cost", "latency_ms", "permissions"}
            if not required <= spec.keys():
                raise ValueError(f"incomplete engine spec: {engine_id}")
            if spec["implementation_kind"] not in {"deterministic", "deterministic_scoring", "language_model_bound"}:
                raise ValueError(f"unknown implementation kind: {engine_id}")
            if any(p not in {"reason.advisory", "reason.internal"} for p in spec["permissions"]):
                raise ValueError(f"engine grants disallowed permission: {engine_id}")

    def ids(self) -> tuple[str, ...]:
        return tuple(self.specs)

    def spec(self, engine_id: str) -> dict[str, Any]:
        try:
            return dict(self.specs[engine_id])
        except KeyError:
            raise KeyError(f"unknown inference engine: {engine_id}") from None

    def capable(self, capabilities: set[str]) -> tuple[str, ...]:
        return tuple(
            engine_id
            for engine_id, spec in self.specs.items()
            if capabilities <= set(spec["capabilities"])
        )


def _require(mapping: dict[str, Any], *keys: str) -> None:
    missing = [key for key in keys if key not in mapping]
    if missing:
        raise ValueError("missing required input(s): " + ", ".join(missing))


def _deduce(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "antecedent", "consequent", "rule")
    rule = payload["rule"]
    if rule not in {"modus_ponens", "modus_tollens", "affirming_consequent", "denying_antecedent"}:
        raise ValueError(f"unsupported deductive rule: {rule}")
    result = deduce(
        antecedent=payload["antecedent"], consequent=payload["consequent"],
        antecedent_true=payload.get("antecedent_true"), consequent_true=payload.get("consequent_true"),
        premise_evidence=payload.get("premise_evidence", False), requested_rule=rule,
    )
    # Preserve the Hyper-Inference presentation contract while sharing rule logic.
    proposition = f"not ({payload['antecedent']})" if result.valid and rule == "modus_tollens" else result.conclusion
    conclusion = {
        "conclusion": proposition,
        "valid": result.valid,
        "premise_verified": result.factual_premises_verified,
        "rule": rule,
        "confidence_kind": "formal_rule_validity",
    }
    uncertainties = () if result.valid else ("invalid_rule_application",)
    return EngineResult("reasoning.deductive", True, conclusion, float(result.valid),
                        evidence_ids=tuple(payload.get("evidence_ids", ())),
                        uncertainties=uncertainties, trace=(f"rule={rule}",))


def _induce(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "proposition", "observations")
    summary = summarize_induction(
        ((row.get("supports"), row.get("group")) for row in payload["observations"]),
        minimum=payload.get("minimum", 3),
    )
    total = summary["sample_size"]
    hypothesis = {
        "proposition": payload["proposition"],
        "support": summary["support"],
        "counterexamples": summary["counterexamples"],
        "unknown": summary["unknown"],
        "sample_size": total,
        "distribution_count": summary["distribution_count"],
        "confidence_kind": "observed_support_fraction",
    }
    confidence = round(summary["support"] / total, 4) if total else 0.0
    return EngineResult("reasoning.inductive", True, hypothesis, confidence,
                        uncertainties=summary["uncertainties"], trace=(f"n={total}",))


def _abduce(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "observations", "hypotheses")
    observations = list(payload["observations"])
    hypotheses = list(payload["hypotheses"])
    if not hypotheses:
        raise ValueError("abduction requires at least one hypothesis")
    scored: list[tuple[float, dict[str, Any]]] = []
    for hypothesis in hypotheses:
        explains = set(hypothesis.get("explains", ()))
        coverage = len(explains & set(range(len(observations)))) / max(1, len(observations))
        prior = float(hypothesis.get("prior", 0.5))
        if not 0.0 <= prior <= 1.0:
            raise ValueError("hypothesis prior must be within [0,1]")
        simplicity = 1.0 / (1.0 + len(explains))
        score = round(0.5 * coverage + 0.3 * prior + 0.2 * simplicity, 4)
        scored.append((score, dict(hypothesis)))
    scored.sort(key=lambda pair: (-pair[0], pair[1].get("id", "")))
    best = scored[0]
    tied = len(scored) > 1 and math.isclose(best[0], scored[1][0], abs_tol=1e-9)
    conclusion = {
        "best_explanation": best[1],
        "ranked_hypotheses": [item for _, item in scored],
        "underdetermined": tied,
    }
    uncertainties = ("underdetermined_explanation",) if tied else ()
    return EngineResult("reasoning.abductive", True, conclusion, best[0],
                        uncertainties=uncertainties, trace=(f"scored={len(scored)}",))


def _causal(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "model", "claim")
    model = payload["model"]
    edges = list(model.get("edges", ()))
    nodes = set(model.get("nodes", ()))
    for edge in edges:
        if edge[0] not in nodes or edge[1] not in nodes:
            raise ValueError("causal edge references an unknown node")
    adjacency: dict[str, list[str]] = {node: [] for node in nodes}
    for source, target in edges:
        adjacency[source].append(target)

    def reaches(start: str, goal: str) -> bool:
        # A global visited set bounds traversal to the supplied graph.
        seen = {start}
        pending = [start]
        while pending:
            for nxt in adjacency[pending.pop()]:
                if nxt == goal:
                    return True
                if nxt not in seen:
                    seen.add(nxt)
                    pending.append(nxt)
        return False

    cause = payload["claim"].get("cause")
    effect = payload["claim"].get("effect")
    relation = None
    if cause not in nodes or effect not in nodes:
        raise ValueError("causal claim references an unknown node")
    if cause == effect:
        relation = "absent"
    else:
        direct = (cause, effect) in [tuple(edge) for edge in edges]
        indirect = not direct and reaches(cause, effect)
        if direct:
            relation = "direct"
        elif indirect:
            relation = "indirect"
        else:
            relation = "absent"
    conclusion = {"consistent": relation in {"direct", "indirect"}, "relation": relation,
                  "cause": cause, "effect": effect}
    confidence = 1.0 if relation in {"direct", "indirect"} else 0.0
    return EngineResult("reasoning.causal", True, conclusion, confidence,
                        trace=(f"relation={relation}",))


def _bayesian(payload: dict[str, Any]) -> EngineResult:
    """One binary observation, conditional on caller-supplied parameters."""
    _require(payload, "prior", "likelihood_positive", "likelihood_negative", "evidence_observed")
    probabilities = tuple(payload[key] for key in ("prior", "likelihood_positive", "likelihood_negative"))
    if any(type(value) not in (int, float) or not 0.0 <= value <= 1.0 for value in probabilities):
        raise ValueError("bayesian probabilities must be finite numeric values within [0,1]")
    observed = payload["evidence_observed"]
    if type(observed) is not bool:
        raise ValueError("evidence_observed must be boolean")

    # A single update never multiplies independent likelihoods. If a caller
    # supplies prior provenance, reject explicit reuse of the same observation.
    def evidence_ids(key: str) -> tuple[str, ...]:
        ids = payload.get(key, ())
        if not isinstance(ids, (list, tuple)) or any(
            not isinstance(item, str) or not item or item.strip() != item for item in ids
        ) or len(set(ids)) != len(ids):
            raise ValueError("evidence identifiers must be unique nonempty strings")
        return tuple(ids)

    current_ids = evidence_ids("evidence_ids")
    prior_ids = evidence_ids("prior_evidence_ids")
    if set(current_ids).intersection(prior_ids):
        raise ValueError("observation already included in prior evidence")

    prior, lik_pos, lik_neg = map(float, probabilities)
    # Exact arithmetic over bounded binary64 inputs avoids underflow, loss in
    # complementary likelihoods and accidental certainty from decimal rounding.
    p, positive, negative = map(Fraction, (prior, lik_pos, lik_neg))
    if not observed:
        positive, negative = 1 - positive, 1 - negative
    numerator = p * positive
    other = (1 - p) * negative
    total = numerator + other
    posterior = float(numerator / total) if total else None
    complement = float(other / total) if total else None
    conclusion = {
        "posterior": posterior,
        "posterior_complement": complement,
        "probability_kind": "conditional_event_probability",
        "confidence_kind": "not_assessed",
        "prior": prior,
        "likelihood_positive": lik_pos,
        "likelihood_negative": lik_neg,
        "evidence_observed": observed,
        "prior_evidence_ids": prior_ids,
    }
    uncertainties = ["parameter_grounding_and_calibration_unverified"]
    if not current_ids:
        uncertainties.append("observation_provenance_missing")
    if not prior_ids:
        uncertainties.append("prior_provenance_missing")
    if not total:
        uncertainties.append("zero_probability_evidence")
    elif (numerator and posterior in (0.0, 1.0) and other) or (other and complement in (0.0, 1.0) and numerator):
        uncertainties.append("binary64_boundary_rounding")
    return EngineResult(
        "reasoning.bayesian", bool(total), conclusion, 0.0,
        evidence_ids=current_ids, uncertainties=tuple(uncertainties),
        trace=("bayes_update" if total else "undefined_bayes_update",),
    )


def _probabilistic(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "values")
    raw = payload["values"]
    if not isinstance(raw, (list, tuple)) or not raw or any(type(value) not in (int, float) for value in raw):
        raise ValueError("probabilistic reasoning requires numeric values")
    try:
        values = list(map(float, raw))
        if any(not math.isfinite(value) for value in values):
            raise ValueError("probabilistic reasoning requires finite values")
        mean = math.fsum(value / len(values) for value in values)
        variance = math.fsum((value - mean) ** 2 / len(values) for value in values)
    except (OverflowError, ValueError) as exc:
        raise ValueError("summary statistics exceed finite range or have invalid values") from exc
    if not math.isfinite(mean) or not math.isfinite(variance):
        raise ValueError("summary statistics exceed finite range")
    method = payload.get("method", "summary_statistics")
    if method not in ("summary_statistics", "distribution"):
        raise ValueError("unknown probabilistic reasoning method")
    entropy = None
    if method == "distribution":
        if any(not 0 <= value <= 1 for value in values) or not math.isclose(
            math.fsum(values), 1.0, rel_tol=0.0, abs_tol=1e-12
        ):
            raise ValueError("distribution requires normalized probabilities")
        entropy = -math.fsum(value * math.log(value) for value in values if value > 0)
    conclusion = {"mean": round(mean, 4), "variance": round(variance, 4),
                  "entropy": entropy, "sample_size": len(values),
                  "value_kind": "probability_mass" if method == "distribution" else "descriptive_sample",
                  "confidence_kind": "not_assessed"}
    return EngineResult("reasoning.probabilistic", True, conclusion, 0.0,
                        uncertainties=("calibration_not_assessed",), trace=("summary_statistics",))


def _analogical(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "source", "target")
    source = payload["source"].get("features", payload["source"])
    target = payload["target"].get("features", payload["target"])
    if not isinstance(source, dict) or not isinstance(target, dict):
        raise ValueError("analogical features must be mappings")
    shared = [key for key in source if key in target]
    matched = [key for key in shared if source[key] == target[key]]
    union = set(source) | set(target)
    jaccard = len(shared) / len(union) if union else 0.0
    value_match = len(matched) / len(shared) if shared else 0.0
    similarity = round(0.6 * jaccard + 0.4 * value_match, 4)
    conclusion = {"similarity": similarity, "shared_features": sorted(matched)}
    return EngineResult("reasoning.analogical", True, conclusion, similarity,
                        trace=(f"jaccard={round(jaccard,4)}",))


def _counterfactual(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "world", "intervention", "query")
    world = dict(payload["world"])
    intervention = dict(payload["intervention"])
    query = payload["query"]
    original = world.get(query)
    edits = [var for var in intervention if var in world and world[var] != intervention[var]]
    world.update(intervention)
    value = world.get(query)
    conclusion = {"counterfactual_value": value, "minimal_edits": edits,
                  "original_value": original, "intervened": dict(intervention)}
    # A dictionary intervention is not a structural causal model.
    direct = query in intervention
    conclusion["causal_effect_established"] = False
    conclusion["direct_assignment_only"] = direct
    return EngineResult("reasoning.counterfactual", direct, conclusion, 0.0,
                        uncertainties=("structural_causal_model_missing",), trace=(f"edits={len(edits)}",))


def _temporal(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "events")
    events = payload["events"]
    if not events or len(events) > 10000:
        raise ValueError("temporal reasoning requires 1 to 10000 events")
    ordering: dict[str, int] = {}
    violations: list[str] = []
    ids = [event.get("id") for event in events]
    if any(not isinstance(event_id, str) or not event_id for event_id in ids) or len(set(ids)) != len(ids):
        raise ValueError("temporal event identities must be unique nonempty strings")
    adjacency = {event_id: set() for event_id in ids}
    indegree = dict.fromkeys(ids, 0)
    for event in events:
        event_id = event["id"]
        at = event.get("at")
        if at is not None:
            if type(at) is not int:
                raise ValueError("temporal timestamps must be integers")
            ordering[event_id] = at
        for relation in ("before", "after"):
            other = event.get(relation)
            if other is None:
                continue
            if other not in adjacency:
                raise ValueError("temporal reference is not declared")
            source, target = (event_id, other) if relation == "before" else (other, event_id)
            if target not in adjacency[source]:
                adjacency[source].add(target)
                indegree[target] += 1
    pending = [node for node in ids if indegree[node] == 0]
    visited = 0
    # Propagate the greatest known predecessor timestamp, including via untimed events.
    lower_bound: dict[str, int] = {}
    while pending:
        node = pending.pop()
        visited += 1
        if node in ordering:
            if node in lower_bound and ordering[node] <= lower_bound[node]:
                violations.append(f"{node} violates a predecessor timestamp")
            lower_bound[node] = max(ordering[node], lower_bound.get(node, ordering[node]))
        for target in adjacency[node]:
            if node in lower_bound:
                lower_bound[target] = max(lower_bound[node], lower_bound.get(target, lower_bound[node]))
            indegree[target] -= 1
            if indegree[target] == 0:
                pending.append(target)
    if visited != len(ids):
        violations.append("temporal_order_cycle")
    incomplete = len(ordering) != len(ids)
    conclusion = {"consistent": False if violations else None if incomplete else True,
                  "violations": violations, "ordering": ordering}
    uncertainties = tuple(violations) + (("missing_event_timestamps",) if incomplete else ())
    return EngineResult("reasoning.temporal", True, conclusion, 0.0 if uncertainties else 1.0,
                        uncertainties=uncertainties, trace=("bounded_topological_ordering",))


def _spatial(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "points", "relation")
    points = {key: tuple(value) for key, value in payload["points"].items()}
    relation = payload["relation"]
    left, right = relation["a"], relation["b"]
    if left not in points or right not in points:
        raise ValueError("spatial relation references an unknown point")
    if any(not point or any(not math.isfinite(value) for value in point) for point in points.values()):
        raise ValueError("spatial coordinates must be finite and nonempty")
    distance = math.dist(points[left], points[right])
    kind = relation.get("kind", "near")
    threshold = float(relation.get("threshold", 10.0))
    if not math.isfinite(distance) or not math.isfinite(threshold) or threshold < 0:
        raise ValueError("spatial distance and threshold must be finite and nonnegative")
    satisfied = False
    if kind == "near":
        satisfied = distance <= threshold
    elif kind == "far":
        satisfied = distance > threshold
    elif kind == "contained":
        center, radius = points[left], threshold
        satisfied = math.dist(points[right], center) <= radius
    else:
        raise ValueError(f"unsupported spatial relation: {kind}")
    conclusion = {"satisfied": satisfied, "distance": round(distance, 4), "kind": kind}
    return EngineResult("reasoning.spatial", True, conclusion, float(satisfied),
                        trace=(f"distance={round(distance,4)}",))


def _constraint(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "variables", "domains", "constraints")
    variables = list(payload["variables"])
    if len(variables) > 64 or len(set(variables)) != len(variables):
        raise ValueError("constraint variables must be unique and limited to 64")
    if set(payload["domains"]) != set(variables):
        raise ValueError("constraint domains must match declared variables")
    domains = {var: list(payload["domains"][var]) for var in variables}
    constraints = list(payload["constraints"])
    if len(constraints) > 256 or any(len(domain) > 256 for domain in domains.values()):
        raise ValueError("constraint input exceeds bounded solver limits")
    declared = set(variables)
    for constraint in constraints:
        refs = constraint["vars"]
        op = constraint["type"]
        if op not in {"eq", "neq", "lt"} or len(refs) < 2 or not set(refs) <= declared:
            raise ValueError("invalid constraint operation or variable reference")
        if op == "lt" and len(refs) != 2:
            raise ValueError("lt requires exactly two variables")
    requested_budget = payload.get("max_nodes", 10000)
    if type(requested_budget) is not int or not 1 <= requested_budget <= 10000:
        raise ValueError("constraint max_nodes must be in [1,10000]")
    visited = 0

    class SearchBudgetExhausted(Exception):
        pass

    def satisfied(assignment: dict[str, Any], constraint: dict[str, Any]) -> bool:
        # Equality and all-different are monotone under partial assignment:
        # a violation cannot be repaired by assigning more variables.
        values = [assignment[var] for var in constraint["vars"] if var in assignment]
        op = constraint["type"]
        if op == "neq":
            return len(set(values)) == len(values)
        if op == "eq":
            return len(set(values)) <= 1
        if op == "lt":
            return len(values) < 2 or values[0] < values[1]
        raise ValueError(f"unsupported constraint type: {op}")

    assignment: dict[str, Any] = {}
    def backtrack(index: int) -> bool:
        nonlocal visited
        if index == len(variables):
            return True
        var = variables[index]
        for value in domains[var]:
            if visited >= requested_budget:
                raise SearchBudgetExhausted
            visited += 1
            candidate = {**assignment, var: value}
            if all(satisfied(candidate, c) for c in constraints):
                assignment[var] = value
                if backtrack(index + 1):
                    return True
                del assignment[var]
        return False

    try:
        satisfiable = backtrack(0)
    except SearchBudgetExhausted:
        return EngineResult("reasoning.constraint", False, {"satisfiable": None, "assignment": None}, 0.0,
                            uncertainties=("search_budget_exhausted",), trace=(f"visited={visited}",))
    conclusion = {"satisfiable": satisfiable, "assignment": assignment if satisfiable else None}
    return EngineResult("reasoning.constraint", True, conclusion, float(satisfiable),
                        trace=("backtracking_search", f"visited={visited}"),)


def _meta(payload: dict[str, Any]) -> EngineResult:
    _require(payload, "objective", "strategies")
    strategies = payload["strategies"]
    if type(strategies) not in (list, tuple) or not strategies:
        raise ValueError("meta-reasoning requires a nonempty strategy array")
    scored: list[tuple[float, str, Any]] = []
    seen: set[str] = set()
    for strategy in strategies:
        if not isinstance(strategy, dict):
            raise ValueError("strategy must be an object")
        name = strategy.get("name")
        if type(name) is not str or not name or name != name.strip() or not name.isprintable() or name in seen:
            raise ValueError("strategy identity must be nonblank and unique")
        seen.add(name)
        available = strategy.get("available", True)
        if type(available) is not bool:
            raise ValueError("strategy availability must be boolean")
        if not available:
            continue
        requires = strategy.get("requires", ())
        if (type(requires) not in (list, tuple)
                or any(type(item) is not str or not item or item != item.strip() or not item.isprintable()
                       for item in requires)
                or len(set(requires)) != len(requires)):
            raise ValueError("strategy requirements must contain unique nonblank identifiers")
        gain, cost = strategy.get("expected_information_gain", 0.0), strategy.get("cost", 1.0)
        if type(gain) not in (int, float) or type(cost) not in (int, float):
            raise ValueError("strategy gain and cost must be finite numeric values")
        try:
            gain, cost = float(gain), float(cost)
        except OverflowError:
            raise ValueError("strategy gain and cost must be finite numeric values") from None
        if not math.isfinite(cost) or cost <= 0 or not math.isfinite(gain) or not 0 <= gain <= 1:
            raise ValueError("strategy cost must be positive and gain finite within [0,1]")
        score = gain / cost
        if not math.isfinite(score):
            raise ValueError("strategy score exceeds finite range")
        scored.append((score, name, requires))
    # Never let presentation rounding change the actual strategy selection.
    scored.sort(key=lambda item: (-item[0], item[1]))
    alternatives = [{"name": name, "score": round(score, 4), "requires": requires}
                    for score, name, requires in scored]
    selected = alternatives[0] if alternatives else None
    conclusion = {"selected_strategy": selected, "alternatives": alternatives}
    confidence = round(min(1.0, selected["score"]), 4) if selected else 0.0
    uncertainties = ("no_available_strategy",) if not selected else ()
    return EngineResult("reasoning.meta", True, conclusion, confidence,
                        uncertainties=uncertainties, trace=("strategy_selection",))

_DISPATCH: dict[str, Callable[[dict[str, Any]], EngineResult]] = {
    "reasoning.deductive": _deduce,
    "reasoning.inductive": _induce,
    "reasoning.abductive": _abduce,
    "reasoning.causal": _causal,
    "reasoning.bayesian": _bayesian,
    "reasoning.probabilistic": _probabilistic,
    "reasoning.analogical": _analogical,
    "reasoning.counterfactual": _counterfactual,
    "reasoning.temporal": _temporal,
    "reasoning.spatial": _spatial,
    "reasoning.constraint": _constraint,
    "reasoning.meta": _meta,
}


def run_engine(engine_id: str, payload: dict[str, Any]) -> EngineResult:
    """Run one registered engine with a validated evidence contract."""
    registry = InferenceEngineRegistry()
    registry.spec(engine_id)  # fail closed on unknown identity
    runner = _DISPATCH.get(engine_id)
    if runner is None:
        raise NotImplementedError(f"no deterministic implementation for {engine_id}")
    if engine_id == "reasoning.bayesian":
        # Existing privacy-bounded observation path; never export inputs, IDs
        # or probabilities to operational telemetry.
        with span("orqevia.reasoning.bayesian", {"component": "inference", "operation": "bayesian"}) as observation:
            result = runner(payload)
            observation.set_attribute("status", "computed" if result.ok else "abstained")
            return result
    return runner(payload)
