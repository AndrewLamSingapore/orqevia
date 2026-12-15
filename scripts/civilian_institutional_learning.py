"""GENESIS learning experiment: synthetic evidence only; no runtime authority."""

import json

from app.academy import Academy
from app.governed_knowledge import MemoryClass, Scope
from scripts.civilian_predictive_benchmark import fingerprint, run_benchmark, compare_series
from scripts.civilian_predictive_decision import assess_benchmark

SCHEMA = "orqevia.civilian.synthetic-learning.v1"
# These are source-visible, disjoint evaluation fixtures, not a blind external test.
EVALUATION = (
    ("constant", (3100,) * 10),
    ("linear", (3100, 3115, 3130, 3145, 3160, 3175, 3190, 3205, 3220, 3235)),
    ("reversal", (3100, 3115, 3130, 3145, 3160, 3175, 3160, 3145, 3130, 3115)),
    ("oscillation", (3100, 3130, 3100, 3130, 3100, 3130, 3100, 3130, 3100, 3130)),
)
SOURCE = "scripts/civilian_institutional_learning.py"


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _training(raw):
    # The preceding decision gate rejects incomplete or manipulated reports.
    decision = assess_benchmark(raw)
    benchmark = run_benchmark()
    lessons = {}
    for name, family in sorted(benchmark["families"].items()):
        losses = sum(abs(c["trend"] - c["actual"]) > abs(c["persistence"] - c["actual"]) for c in family["cases"])
        wins = sum(abs(c["trend"] - c["actual"]) < abs(c["persistence"] - c["actual"]) for c in family["cases"])
        lessons[name] = {
            "training_family_sha256": family["dataset_sha256"],
            "trend_wins": wins,
            "trend_losses": losses,
            "ties": family["holdout_count"] - wins - losses,
            "recurring_weakness": losses >= 2,
            "selected": "trend" if family["trend_mae"] < family["baseline_mae"] else "persistence",
        }
    return decision, lessons


def learning_report(raw):
    """Learn a family-labelled policy on prior cases, then freeze and evaluate it."""
    decision, lessons = _training(raw)
    academy = Academy()
    training = academy.submit_training_attempt(
        "a10",
        "data",
        "s-data-01",
        tokens=0,
        wall_seconds=0,
        result={"decision_sha256": decision["decision_sha256"], "lessons": lessons},
    )
    # Only deterministic fields are exported, never wall-clock or attempt IDs.
    policy_sha = fingerprint(lessons)
    families = {}
    for name, values in EVALUATION:
        report = compare_series(values)
        lesson = lessons[name]
        if report["dataset_sha256"] == lesson["training_family_sha256"]:
            raise ValueError("training and evaluation overlap")
        cases = report["cases"]
        prior = sum(abs(c["trend"] - c["actual"]) for c in cases)
        learned = sum(abs(c[lesson["selected"]] - c["actual"]) for c in cases)
        persistence = sum(abs(c["persistence"] - c["actual"]) for c in cases)
        families[name] = {
            "dataset_sha256": report["dataset_sha256"],
            "count": len(cases),
            "prior_error": prior,
            "learned_error": learned,
            "persistence_error": persistence,
            "cases": cases,
            "selected": lesson["selected"],
        }
    totals = {
        key: sum(f[key] for f in families.values())
        for key in ("count", "prior_error", "learned_error", "persistence_error")
    }
    assessment = academy.submit_assessment(
        "a10", "data", "s-data-02", outcome={"policy_sha256": policy_sha, "totals": totals}
    )
    result = {
        "schema": SCHEMA,
        "scope": "synthetic_only",
        "verification": "same_source_recomputed",
        "decision_sha256": decision["decision_sha256"],
        "policy_sha256": policy_sha,
        "lessons": lessons,
        "evaluation": families,
        "totals": totals,
        "academy_training": training["scenario_id"],
        "academy_assessment": assessment["scenario_id"],
        "academy_status": assessment["status"],
        "improved_over_trend": totals["learned_error"] < totals["prior_error"],
        "improved_over_persistence": totals["learned_error"] < totals["persistence_error"],
        "limitations": [
            "source_visible_designed_fixtures",
            "given_family_labels",
            "no_independent_verifier",
            "no_live_learning",
            "no_library_skill_publication",
        ],
        "action_authorized": False,
        "publication_authorized": False,
    }
    result["receipt_sha256"] = fingerprint(result)
    return result


def _expected():
    return learning_report(_encode(run_benchmark()).encode("utf-8"))


def retain_candidate(store, context, report):
    """Persist only recomputed receipts as owner-private non-authoritative inference.

    The caller supplies an already authenticated context and an explicit store.
    This adapter does not authenticate callers or publish Library skills.
    """
    if context.actor_type != "OWNER" or not context.actor_id:
        raise PermissionError("owner context required")
    expected = _expected()
    if _encode(report) != _encode(expected):
        raise ValueError("learning receipt mismatch")
    sha = expected["receipt_sha256"]
    record = store.write(
        context=context,
        memory_key="genesis-learning-" + sha,
        memory_class=MemoryClass.INFERENCE,
        scope=Scope.OWNER_PRIVATE,
        scope_id=context.actor_id,
        value=expected,
        source=SOURCE,
        source_version=SCHEMA,
        source_authority="INFERENCE",
        verification_ref=sha,
        write_request_id=fingerprint([SCHEMA, context.actor_id, sha]),
    )
    return retrieve_candidate(store, context, record["record_id"])


def retrieve_candidate(store, context, record_id):
    """Revalidate stored content and provenance before returning advisory evidence."""
    if context.actor_type != "OWNER" or not context.actor_id:
        raise PermissionError("owner context required")
    record = store.get(record_id, context=context)
    expected = _expected()
    sha = expected["receipt_sha256"]
    if (
        record["scope"] != Scope.OWNER_PRIVATE.value
        or record["scope_id"] != context.actor_id
        or record["memory_class"] != MemoryClass.INFERENCE.value
        or record["source_authority"] != "INFERENCE"
        or record["source"] != SOURCE
        or record["source_version"] != SCHEMA
        or record["verification_ref"] != sha
        or record["memory_key"] != "genesis-learning-" + sha
        or record["content_is_authority"] is not False
        or _encode(record["value"]) != _encode(expected)
    ):
        raise ValueError("stored learning evidence mismatch")
    return record


def evaluate_retained_candidate(store, context, record_id):
    """Use the retrieved, revalidated policy on a third fixed synthetic cycle."""
    record = retrieve_candidate(store, context, record_id)
    candidate = record["value"]
    # New synthetic series, distinct from both prior sets. Family labels are given.
    followup = (
        ("constant", (2800,) * 10),
        ("linear", (2800, 2820, 2840, 2860, 2880, 2900, 2920, 2940, 2960, 2980)),
        ("reversal", (2800, 2820, 2840, 2860, 2880, 2900, 2880, 2860, 2840, 2820)),
        ("oscillation", (2800, 2840, 2800, 2840, 2800, 2840, 2800, 2840, 2800, 2840)),
    )
    families = {}
    for name, values in followup:
        lesson = candidate["lessons"][name]
        evidence = compare_series(values)
        if evidence["dataset_sha256"] in (
            lesson["training_family_sha256"],
            candidate["evaluation"][name]["dataset_sha256"],
        ):
            raise ValueError("evaluation overlap")
        cases = evidence["cases"]
        families[name] = {
            "dataset_sha256": evidence["dataset_sha256"],
            "count": len(cases),
            "selected": lesson["selected"],
            "cases": cases,
            "prior_error": sum(abs(c["trend"] - c["actual"]) for c in cases),
            "learned_error": sum(abs(c[lesson["selected"]] - c["actual"]) for c in cases),
            "persistence_error": sum(abs(c["persistence"] - c["actual"]) for c in cases),
        }
    totals = {
        k: sum(f[k] for f in families.values()) for k in ("count", "prior_error", "learned_error", "persistence_error")
    }
    result = {
        "schema": SCHEMA,
        "scope": "synthetic_followup_only",
        "parent_receipt_sha256": candidate["receipt_sha256"],
        "policy_sha256": candidate["policy_sha256"],
        "families": families,
        "totals": totals,
        "improved_over_trend": totals["learned_error"] < totals["prior_error"],
        "improved_over_persistence": totals["learned_error"] < totals["persistence_error"],
        "action_authorized": False,
        "publication_authorized": False,
    }
    result["receipt_sha256"] = fingerprint(result)
    return result


def causal_learning_report(values):
    """Synthetic online strategy selection, without a supplied family label.

    At each target, learn only from the last four observable one-step errors.
    Ties choose persistence. The current target is scored only after selection.
    This experiment neither promotes a policy nor alters the live runtime.
    """
    from scripts.civilian_predictive_benchmark import TRAIN

    benchmark = compare_series(values)
    values = tuple(values)
    cases = []
    for i, case in enumerate(benchmark["cases"], start=TRAIN):
        start = max(2, i - 4)
        losses = {
            "persistence": sum(abs(values[j] - values[j - 1]) for j in range(start, i)),
            "trend": sum(abs(values[j] - (2 * values[j - 1] - values[j - 2]))
                         for j in range(start, i)),
        }
        selected = "trend" if losses["trend"] < losses["persistence"] else "persistence"
        cases.append({
            **case, "selected": selected, "historical_losses": losses,
            "history_count": i - start, "prediction": case[selected],
        })
    totals = {
        "count": len(cases),
        "adaptive_error": sum(abs(c["prediction"] - c["actual"]) for c in cases),
        "trend_error": sum(abs(c["trend"] - c["actual"]) for c in cases),
        "persistence_error": sum(abs(c["persistence"] - c["actual"]) for c in cases),
    }
    report = {
        "schema": "orqevia.civilian.causal-learning.v1",
        "dataset_sha256": benchmark["dataset_sha256"],
        "scope": "synthetic_only",
        "window": 4,
        "cases": cases,
        "totals": totals,
        "improved_over_trend": totals["adaptive_error"] < totals["trend_error"],
        "improved_over_persistence": totals["adaptive_error"] < totals["persistence_error"],
        "limitations": [
            "fixed_window_not_independently_qualified",
            "synthetic_one_step_forecasting_only",
            "no_live_learning_or_promotion",
        ],
        "action_authorized": False,
        "publication_authorized": False,
    }
    report["receipt_sha256"] = fingerprint(report)
    return report


if __name__ == "__main__":
    print(json.dumps(_expected(), sort_keys=True, indent=2, allow_nan=False))
