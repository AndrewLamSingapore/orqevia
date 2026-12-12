"""Offline GENESIS metacognitive audit; no deployment or publication authority."""

from app.metacognition import (
    Evidence,
    Hypothesis,
    assess,
    brier_score,
    compete_hypotheses,
    expected_calibration_error,
)
from scripts.civilian_institutional_learning import EVALUATION, learning_report
from scripts.civilian_predictive_benchmark import FIXTURES, fingerprint

SCHEMA = "orqevia.civilian.synthetic-metacognition.v1"
# Same family labels, deliberately changed dynamics. Not blind or measured evidence.
SHIFT = (
    ("constant", (3200,) * 10),
    ("linear", (3200, 3230, 3200, 3230, 3200, 3230, 3200, 3230, 3200, 3230)),
    ("reversal", (3200, 3230, 3200, 3230, 3200, 3230, 3200, 3230, 3200, 3230)),
    ("oscillation", (3200, 3230, 3260, 3290, 3320, 3350, 3380, 3410, 3440, 3470)),
)


def arithmetic(values):
    """Separate integer implementation, sharing only source-visible fixture inputs."""
    errors = []
    for i in range(6, len(values)):
        errors.append((abs(values[i] - values[i - 1]), abs(values[i] - 2 * values[i - 1] + values[i - 2])))
    return errors


def _policy():
    result = {}
    for name, values in FIXTURES:
        errors = arithmetic(values)
        wins = sum(trend < baseline for baseline, trend in errors)
        losses = sum(trend > baseline for baseline, trend in errors)
        selected = "trend" if sum(t for _, t in errors) < sum(b for b, _ in errors) else "persistence"
        result[name] = {"wins": wins, "losses": losses, "ties": len(errors) - wins - losses, "selected": selected}
    return result


def _evaluate(fixtures, policy):
    families = {}
    for name, values in fixtures:
        errors = arithmetic(values)
        selected = policy[name]["selected"]
        families[name] = {
            "count": len(errors),
            "persistence_error": sum(b for b, _ in errors),
            "prior_error": sum(t for _, t in errors),
            "learned_error": sum(t if selected == "trend" else b for b, t in errors),
        }
    totals = {key: sum(row[key] for row in families.values()) for key in next(iter(families.values()))}
    return families, totals


def crosscheck_learning(report):
    """Cross-check numeric outcomes and policy; not a second full receipt verifier."""
    policy = _policy()
    if set(report["lessons"]) != set(policy) or set(report["evaluation"]) != set(policy):
        raise ValueError("learning family mismatch")
    for name, expected in policy.items():
        lesson = report["lessons"][name]
        observed = {key: lesson[key] for key in ("ties", "selected")}
        observed.update(wins=lesson["trend_wins"], losses=lesson["trend_losses"])
        if fingerprint(observed) != fingerprint(expected):
            raise ValueError("learning policy mismatch")
    families, totals = _evaluate(EVALUATION, policy)
    for name, expected in families.items():
        observed = {key: report["evaluation"][name][key] for key in expected}
        if fingerprint(observed) != fingerprint(expected):
            raise ValueError("learning family error mismatch")
    if fingerprint(report["totals"]) != fingerprint(totals):
        raise ValueError("learning total mismatch")
    return policy, totals


def audit_learning(raw):
    """Challenge prior learning with distribution shift and withhold promotion on regression."""
    report = learning_report(raw)
    policy, previous = crosscheck_learning(report)
    families, shifted = _evaluate(SHIFT, policy)
    regressions = sorted(name for name, row in families.items() if row["learned_error"] > row["persistence_error"])
    claim = "learned policy improves on persistence across evaluated conditions"
    prior_improved = previous["learned_error"] < previous["persistence_error"]
    shift_improved = shifted["learned_error"] < shifted["persistence_error"]
    evidence = (
        Evidence("prior-evaluation", claim, prior_improved, "deterministic_tool", 1),
        Evidence("shift-evaluation", claim, shift_improved, "deterministic_tool", 2),
    )
    belief = assess(claim, evidence)
    alternatives = compete_hypotheses(
        (
            Hypothesis(
                "improvement",
                claim,
                0.5,
                tuple(e.evidence_id for e in evidence if e.supports),
                tuple(e.evidence_id for e in evidence if not e.supports),
            ),
            Hypothesis("shift", "policy may regress under distribution shift", 0.5),
        ),
        evidence,
    )
    # Laplace-smoothed prior frequency of strict trend wins, evaluated on new outcomes.
    predictions = []
    for name, values in SHIFT:
        prior = policy[name]
        p = (prior["wins"] + 1) / (prior["wins"] + prior["losses"] + prior["ties"] + 2)
        predictions.extend((p, trend < baseline) for baseline, trend in arithmetic(values))
    result = {
        "schema": SCHEMA,
        "scope": "synthetic_only",
        "parent_receipt_sha256": report["receipt_sha256"],
        "numeric_crosscheck": "separate_arithmetic_shared_fixtures",
        "prior_totals": previous,
        "shifted_totals": shifted,
        "shifted_families": families,
        "regressed_families": regressions,
        "belief_state": belief.state.value,
        "supporting_evidence": list(belief.evidence_ids),
        "counterevidence": list(belief.counterevidence_ids),
        "hypotheses": [{"id": item.hypothesis_id, "score": item.score, "status": item.status} for item in alternatives],
        "calibration": {
            "count": len(predictions),
            "brier": brier_score(predictions),
            "ece_5_bins": expected_calibration_error(predictions, bins=5),
            "scope": "small_designed_fixture_not_empirical_calibration",
        },
        "disposition": "quarantine_candidate" if regressions else "review_required",
        "fallback": "persistence_advisory_only",
        "action_authorized": False,
        "publication_authorized": False,
        "rollback_executed": False,
    }
    result["receipt_sha256"] = fingerprint(result)
    return result
