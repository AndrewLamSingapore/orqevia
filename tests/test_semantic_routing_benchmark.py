"""Tests for the synthetic semantic-routing evaluation boundary."""

import unittest

from scripts.evaluate_semantic_routing import CASES, evaluate


class FailedClassifier:
    def classify(self, objective, **kwargs):
        return {"status": "abstained", "labels": [], "reason": "RuntimeError"}


class SemanticRoutingBenchmarkTests(unittest.TestCase):
    def test_default_report_does_not_claim_semantic_execution(self):
        report = evaluate()
        self.assertEqual(report["sample_count"], len(CASES))
        self.assertIsNone(report["semantic"])
        self.assertFalse(report["production_quality_validated"])
        self.assertFalse(report["promotion_authorized"])

    def test_failed_inference_receives_no_credit_even_on_unknown_case(self):
        report = evaluate(FailedClassifier())
        self.assertEqual(report["semantic"]["exact_matches"], 0)
        self.assertEqual(report["semantic"]["invalid_or_failed_count"], len(CASES))
        self.assertFalse(report["promotion_authorized"])

    def test_limit_is_enforced(self):
        for limit in (0, len(CASES) + 1, True):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                evaluate(limit=limit)


if __name__ == "__main__":
    unittest.main()
