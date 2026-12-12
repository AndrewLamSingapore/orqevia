"""Recompute fixed synthetic forecast evidence before an advisory decision.

This is same-source reproducibility, not independent verification or authority.
"""

import json

from scripts.civilian_predictive_benchmark import fingerprint, run_benchmark

SCHEMA = "orqevia.civilian.synthetic-decision.v1"
MAX_BYTES = 32768


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate evidence field")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"nonfinite JSON constant: {value}")


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def assess_benchmark(raw):
    """Accept only the exact complete fixed benchmark; never issue a live decision."""
    if type(raw) is not bytes or not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("evidence byte budget")
    try:
        supplied = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_reject_constant)
        supplied_bytes = _canonical(supplied)
    except (UnicodeError, RecursionError) as exc:
        raise ValueError("invalid evidence encoding or depth") from exc
    expected = run_benchmark()
    if supplied_bytes != _canonical(expected):
        raise ValueError("benchmark evidence mismatch")
    families = {}
    total = covered = 0
    for name, family in sorted(expected["families"].items()):
        n = family["holdout_count"]
        total += n
        covered += family["interval_coverage_count"]
        baseline, trend = family["baseline_mae"], family["trend_mae"]
        relation = "better" if trend < baseline else "worse" if trend > baseline else "equal"
        families[name] = {
            "holdout_count": n,
            "baseline_mae": baseline,
            "trend_mae": trend,
            "trend_relative_to_baseline": relation,
            "interval_coverage_count": family["interval_coverage_count"],
        }
    decision = {
        "schema": SCHEMA,
        "dataset_sha256": expected["dataset_sha256"],
        "benchmark_sha256": fingerprint(expected),
        "verification": "same_source_recomputed_synthetic_only",
        "family_results": families,
        "holdout_count": total,
        "interval_coverage_count": covered,
        "limitations": [
            "hand_designed_fixtures",
            "uncalibrated_intervals",
            "no_independent_verifier",
            "no_measured_observations",
        ],
        "decision": "withhold_operational_recommendation",
        "action_authorized": False,
    }
    decision["decision_sha256"] = fingerprint(decision)
    return decision


if __name__ == "__main__":
    print(
        json.dumps(
            assess_benchmark(_canonical(run_benchmark()).encode("utf-8")), sort_keys=True, indent=2, allow_nan=False
        )
    )
