"""Regression tests for the deterministic chronological validation path."""
import itertools

from app.pif.core import History, Observation
from app.pif.validation import _outcome_frequencies, chronological_validation


def test_frequency_counts_preserve_previous_results_exactly():
    states = ("z", "a", "other")
    for size in range(1, 6):
        for labels in itertools.product(states, repeat=size):
            outcomes = [(str(i), label) for i, label in enumerate(labels)]
            previous = {
                state: sum(outcome == state for _, outcome in outcomes) / len(outcomes) for state in states
            }
            actual = _outcome_frequencies(outcomes, states)
            assert actual == previous
            assert list(actual) == list(states)


def test_single_held_out_outcome_has_no_two_half_shift():
    def history(entity, day):
        return History(
            entity,
            (
                Observation("a", f"2026-10-{day:02d}T00:00:00Z", entity + "-start"),
                Observation("b", f"2026-10-{day:02d}T00:00:01Z", entity + "-end"),
            ),
            "fixture",
        )

    report = chronological_validation(
        [history("train", 1), history("test", 3)],
        states=("a", "b"),
        cutoff="2026-10-02T00:00:00Z",
        min_train_transitions=1,
        min_test_transitions=1,
    )
    assert report["status"] == "EVALUATED"
    assert report["test_transitions"] == 1
    assert report["held_out_outcome_shift_total_variation"] is None
    assert report["shift_scope"] == "UNAVAILABLE_FEWER_THAN_TWO_HELD_OUT_OUTCOMES"
    assert report["test_outcome_frequency"] == {"a": 0.0, "b": 1.0}
    assert report["production_quality_validated"] is False
