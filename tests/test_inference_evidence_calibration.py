"""Evidence identity and confidence measurement regression tests."""

import unittest
from types import SimpleNamespace

from app.hyper_inference.uief_integration import _dimension_scores
from app.metacognition import (
    EpistemicState,
    Evidence,
    Hypothesis,
    assess,
    brier_score,
    compete_hypotheses,
    expected_calibration_error,
)
from app.release_gate import _bounded_score
from app.uief import DIMENSION_IDS, UiefError, evaluate_agent


class EvidenceCalibrationAuditTests(unittest.TestCase):
    def test_unknown_source_cannot_gain_weight_from_verification_flag(self):
        row = Evidence("e", "p", True, "unsupported_assertion", 1, independently_verified=True)
        self.assertEqual(row.quality, 0.0)
        self.assertEqual(assess("p", [row]).state, EpistemicState.UNKNOWN)

    def test_duplicate_evidence_does_not_inflate_hypothesis_score(self):
        row = Evidence("e", "p", True, "primary_record", 1)
        single = Hypothesis("h", "p", 0.1, ("e",))
        duplicate = Hypothesis("h", "p", 0.1, ("e", "e", "e"))
        self.assertEqual(compete_hypotheses([single], [row]), compete_hypotheses([duplicate], [row, row]))

    def test_conflicting_duplicate_evidence_identity_rejected(self):
        rows = [
            Evidence("e", "p", True, "primary_record", 1),
            Evidence("e", "p", False, "primary_record", 1),
        ]
        with self.assertRaises(ValueError):
            assess("p", rows)

    def test_unsupported_counterclaim_cannot_override_supported_evidence(self):
        rows = [
            Evidence("yes", "p", True, "primary_record", 1),
            Evidence("no", "p", False, "unsupported_assertion", 1),
        ]
        self.assertEqual(assess("p", rows).state, EpistemicState.SUPPORTED_FACT)

    def test_calibration_rejects_non_boolean_outcomes(self):
        for metric in (brier_score, expected_calibration_error):
            with self.subTest(metric=metric.__name__), self.assertRaises(ValueError):
                metric([(0.5, 2)])

    def test_calibration_rejects_boolean_probability(self):
        with self.assertRaises(ValueError):
            brier_score([(True, True)])

    def test_calibration_bin_budget_is_bounded(self):
        with self.assertRaises(ValueError):
            expected_calibration_error([(0.5, True)], bins=1001)

    def test_uief_rejects_boolean_measurements(self):
        samples = [{"dimension_id": name, "score": 1.0, "confidence": 0.5} for name in DIMENSION_IDS]
        samples[0]["score"] = True
        with self.assertRaises(UiefError):
            evaluate_agent("a01", samples, dataset_id="fixture", evaluator="test")

    def test_release_telemetry_rejects_nonfinite_scores(self):
        for value in (float("nan"), float("inf"), True, 1.1, "1.0"):
            with self.subTest(value=value):
                self.assertEqual(_bounded_score(value), 0.0)

    def test_missing_evidence_is_not_grounded_or_verified(self):
        result = SimpleNamespace(
            channels_selected=["channel.direct"],
            verification={"verified_result": {"candidate": "unsupported"}},
            conclusion={"confidence": 0.9, "verified": False},
            escalation={"required": True},
            evidence_requests=["grounding evidence for objective"],
            contradictions=[],
            evidence_retrieved=0,
            executed_external_action=False,
            trace_id="fixture",
        )
        scores = _dimension_scores(result, 0.1, SimpleNamespace(max_parallel=4))
        self.assertEqual(scores["groundedness"], 0.0)
        self.assertLess(scores["reasoning_validity"], 1.0)


if __name__ == "__main__":
    unittest.main()
