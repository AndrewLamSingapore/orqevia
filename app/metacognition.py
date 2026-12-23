"""Deterministic, authority-neutral metacognitive control primitives.

This module governs *claims about reasoning*.  It deliberately does not expose
an executor: conclusions, retrieved text, memory and model output cannot grant
authority or trigger consequential tools.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import math
from typing import Iterable


class EpistemicState(str, Enum):
    VERIFIED_FACT = "VERIFIED_FACT"
    SUPPORTED_FACT = "SUPPORTED_FACT"
    INFERENCE = "INFERENCE"
    HYPOTHESIS = "HYPOTHESIS"
    ASSUMPTION = "ASSUMPTION"
    UNKNOWN = "UNKNOWN"
    CONTRADICTED = "CONTRADICTED"
    SUPERSEDED = "SUPERSEDED"


SOURCE_WEIGHT = {
    "direct_observation": 1.0,
    "deterministic_tool": .98,
    "primary_record": .92,
    "independent_reproduction": .9,
    "secondary_summary": .65,
    "model_inference": .35,
    "unsupported_assertion": 0.0,
}


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    proposition: str
    supports: bool
    source_kind: str
    observed_at: int
    independently_verified: bool = False
    authoritative: bool = False

    @property
    def quality(self) -> float:
        base = SOURCE_WEIGHT.get(self.source_kind, 0.0)
        return min(1.0, base + (.02 if base > 0 and self.independently_verified else 0.0))


@dataclass
class Belief:
    proposition: str
    state: EpistemicState = EpistemicState.UNKNOWN
    confidence: float = 0.0
    evidence_ids: tuple[str, ...] = ()
    counterevidence_ids: tuple[str, ...] = ()
    unknowns: tuple[str, ...] = ()
    grants_authority: bool = False
    may_trigger_consequential_tool: bool = False


@dataclass(frozen=True)
class Strategy:
    name: str
    requires: frozenset[str]
    expected_information_gain: float
    cost: float
    available: bool = True


@dataclass
class ControlState:
    objective: str
    beliefs: list[Belief] = field(default_factory=list)
    unknowns: list[str] = field(default_factory=list)
    hypotheses: list[str] = field(default_factory=list)
    failed_strategies: list[str] = field(default_factory=list)
    observations: list[str] = field(default_factory=list)
    iterations: int = 0
    disposition: str = "IN_PROGRESS"


@dataclass(frozen=True)
class Hypothesis:
    hypothesis_id: str
    proposition: str
    prior: float
    evidence_ids: tuple[str, ...] = ()
    counterevidence_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class HypothesisAssessment:
    hypothesis_id: str
    score: float
    status: str
    discriminating_evidence_required: bool


def decompose_uncertainty(*, missing_information=False, conflicting_evidence=False,
                          model_disagreement=False, source_unreliable=False,
                          tool_unavailable=False, temporal_ambiguity=False,
                          causal_ambiguity=False) -> tuple[str, ...]:
    dimensions = {
        "missing_information": missing_information,
        "conflicting_evidence": conflicting_evidence,
        "model_disagreement": model_disagreement,
        "source_unreliable": source_unreliable,
        "tool_unavailable": tool_unavailable,
        "temporal_ambiguity": temporal_ambiguity,
        "causal_ambiguity": causal_ambiguity,
    }
    return tuple(name for name, present in dimensions.items() if present)


def _unique_evidence(evidence: Iterable[Evidence]) -> dict[str, Evidence]:
    """Evidence identity is immutable within an assessment."""
    result: dict[str, Evidence] = {}
    for row in evidence:
        if not row.evidence_id or type(row.supports) is not bool:
            raise ValueError("evidence requires an identity and boolean polarity")
        if type(row.independently_verified) is not bool or type(row.authoritative) is not bool:
            raise ValueError("evidence verification and authority flags must be boolean")
        if row.evidence_id in result and result[row.evidence_id] != row:
            raise ValueError("conflicting records share an evidence identity")
        result[row.evidence_id] = row
    return result


def compete_hypotheses(hypotheses: Iterable[Hypothesis], evidence: Iterable[Evidence]) -> tuple[HypothesisAssessment, ...]:
    """Score alternatives without converting the highest score into truth."""
    evidence_by_id = _unique_evidence(evidence)
    output = []
    seen_hypotheses: set[str] = set()
    for hypothesis in hypotheses:
        identity = hypothesis.hypothesis_id
        if not isinstance(identity, str) or not identity.strip() or identity in seen_hypotheses:
            raise ValueError("hypothesis identity must be nonblank and unique")
        seen_hypotheses.add(identity)
        if not isinstance(hypothesis.proposition, str) or not hypothesis.proposition.strip():
            raise ValueError("hypothesis proposition must be nonblank")
        if type(hypothesis.prior) not in (int, float) or not math.isfinite(hypothesis.prior) or not 0 <= hypothesis.prior <= 1:
            raise ValueError("hypothesis prior must be finite and within [0,1]")
        positive_ids = set(hypothesis.evidence_ids)
        negative_ids = set(hypothesis.counterevidence_ids)
        if positive_ids & negative_ids:
            raise ValueError("one evidence identity cannot occupy both hypothesis roles")
        support = oppose = 0.0
        missing = False
        for identities, polarity in ((positive_ids, True), (negative_ids, False)):
            for evidence_id in sorted(identities):
                row = evidence_by_id.get(evidence_id)
                if row is None:
                    missing = True
                    continue
                if row.proposition != hypothesis.proposition or row.supports is not polarity:
                    raise ValueError("hypothesis reference does not match proposition and polarity")
                if polarity:
                    support += row.quality
                else:
                    oppose += row.quality
        score = max(0.0, min(1.0, hypothesis.prior + .2 * support - .25 * oppose))
        status = "CONTRADICTED" if oppose else "SUPPORTED" if support else "HYPOTHESIS"
        output.append(HypothesisAssessment(identity, round(score, 4), status,
                                           missing or bool(oppose) or not support))
    return tuple(sorted(output, key=lambda item: (-item.score, item.hypothesis_id)))


def assess(proposition: str, evidence: Iterable[Evidence]) -> Belief:
    """Assess one proposition while preserving contradiction and provenance."""
    relevant = [e for e in _unique_evidence(evidence).values() if e.proposition == proposition]
    positive = [e for e in relevant if e.supports]
    negative = [e for e in relevant if not e.supports]
    pos = max((e.quality for e in positive), default=0.0)
    neg = max((e.quality for e in negative), default=0.0)
    if pos > 0 and neg > 0:
        state = EpistemicState.CONTRADICTED
        confidence = max(pos, neg) * .5
        unknowns = ("contradiction_requires_discriminating_evidence",)
    elif any(e.authoritative and e.independently_verified and e.quality >= .9 for e in positive):
        state, confidence, unknowns = EpistemicState.VERIFIED_FACT, pos, ()
    elif pos >= .65:
        state, confidence, unknowns = EpistemicState.SUPPORTED_FACT, pos * .85, ()
    elif pos > 0:
        state, confidence = EpistemicState.INFERENCE, pos * .7
        unknowns = ("independent_primary_evidence_missing",)
    elif neg > 0:
        state, confidence = EpistemicState.CONTRADICTED, neg
        unknowns = ()
    else:
        state, confidence = EpistemicState.UNKNOWN, 0.0
        unknowns = ("no_attributable_evidence",)
    return Belief(proposition, state, round(confidence, 4),
                  tuple(e.evidence_id for e in positive),
                  tuple(e.evidence_id for e in negative), unknowns,
                  grants_authority=False, may_trigger_consequential_tool=False)


def select_strategy(strategies: Iterable[Strategy], capabilities: set[str], budget: float,
                    failed: set[str] | None = None) -> Strategy | None:
    """Choose highest bounded information gain per cost, excluding failed paths.

    Availability is caller-supplied evidence, never a truthy hint or execution
    grant. Malformed selection metadata fails closed.
    """
    def finite_number(value):
        if type(value) not in (int, float):
            return False
        try:
            return math.isfinite(value)
        except OverflowError:
            return False

    def identities(values):
        return type(values) in (set, frozenset) and all(
            type(value) is str and value and value == value.strip() and value.isprintable()
            for value in values
        )

    if not finite_number(budget) or budget < 0 or not identities(capabilities):
        raise ValueError("invalid strategy budget or capability evidence")
    if failed is None:
        failed = set()
    if not identities(failed):
        raise ValueError("invalid failed strategy evidence")
    seen = set()
    selected = None
    best = None
    for s in strategies:
        if (not isinstance(s, Strategy) or type(s.name) is not str or not s.name
                or s.name != s.name.strip() or not s.name.isprintable() or s.name in seen):
            raise ValueError("strategy identity must be nonblank and unique")
        seen.add(s.name)
        if type(s.available) is not bool:
            raise ValueError("strategy availability must be boolean")
        if s.available is False:
            continue
        if (not identities(s.requires) or not finite_number(s.expected_information_gain)
                or not 0 <= s.expected_information_gain <= 1 or not finite_number(s.cost) or s.cost <= 0):
            raise ValueError("invalid strategy requirements, gain or cost")
        if s.available is True and s.name not in failed and s.requires <= capabilities and s.cost <= budget:
            score = s.expected_information_gain / s.cost
            if not math.isfinite(score):
                raise ValueError("strategy score exceeds finite range")
            rank = (score, s.expected_information_gain, -s.cost)
            if best is None or rank > best:
                best, selected = rank, s
    return selected


def should_stop(state: ControlState, *, max_iterations: int = 8) -> tuple[bool, str]:
    if state.iterations >= max_iterations:
        return True, "BOUNDED_REASONING_LIMIT"
    recent = state.observations[-3:]
    if len(recent) == 3 and len(set(recent)) == 1:
        return True, "NO_NEW_INFORMATION"
    if state.disposition in {"VERIFIED", "ABSTAIN", "VERIFY_REQUIRED", "DEFERRED"}:
        return True, state.disposition
    return False, "CONTINUE"


def _validated_predictions(predictions: Iterable[tuple[float, bool]]) -> list[tuple[float, bool]]:
    rows = list(predictions)
    if not rows:
        raise ValueError("at least one scored prediction is required")
    if any(type(p) not in (int, float) or not 0 <= p <= 1
           or type(outcome) is not bool for p, outcome in rows):
        raise ValueError("predictions require finite probabilities and boolean outcomes")
    return rows


def brier_score(predictions: Iterable[tuple[float, bool]]) -> float:
    rows = _validated_predictions(predictions)
    return math.fsum((p - float(outcome)) ** 2 for p, outcome in rows) / len(rows)


def logarithmic_loss(predictions: Iterable[tuple[float, bool]]) -> float:
    """Binary proper log loss; impossible observed outcomes score infinity."""
    rows = _validated_predictions(predictions)
    losses = []
    for p, outcome in rows:
        if (outcome and p == 0) or (not outcome and p == 1):
            return math.inf
        losses.append(-math.log(p) if outcome else -math.log1p(-p))
    return math.fsum(losses) / len(rows)


def calibration_bins(
    predictions: Iterable[tuple[float, bool]], bins: int = 10
) -> list[tuple[int, float | None, float | None]]:
    """Equal-width bins: [lower, upper), including 1 in the final bin."""
    from bisect import bisect_right

    rows = _validated_predictions(predictions)
    if type(bins) is not int or not 1 <= bins <= 1000:
        raise ValueError("bins must be an integer in [1,1000]")
    # Compare with the explicit boundaries; int(p * bins) can round a
    # probability immediately below a boundary into the next bin.
    boundaries = [index / bins for index in range(1, bins)]
    groups: list[list[tuple[float, bool]]] = [[] for _ in range(bins)]
    for p, outcome in rows:
        groups[bisect_right(boundaries, p)].append((p, outcome))
    return [
        (len(group), math.fsum(p for p, _ in group) / len(group),
         sum(y for _, y in group) / len(group)) if group else (0, None, None)
        for group in groups
    ]


def expected_calibration_error(predictions: Iterable[tuple[float, bool]], bins: int = 10) -> float:
    groups = calibration_bins(predictions, bins)
    total = sum(count for count, _, _ in groups)
    return math.fsum(
        count / total * abs(mean - rate)
        for count, mean, rate in groups if mean is not None and rate is not None
    )


def revise(previous: Belief, evidence: Iterable[Evidence]) -> Belief:
    """Reassess rather than anchoring; retain prior evidence only via caller input."""
    revised = assess(previous.proposition, evidence)
    if revised.state == EpistemicState.UNKNOWN and previous.state != EpistemicState.UNKNOWN:
        revised.unknowns += ("prior_conclusion_not_carried_without_current_evidence",)
    return revised
