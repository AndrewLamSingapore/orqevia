"""Regression coverage for model-judgment integrity and release decisions."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.answer_evaluator import METRICS, evaluate_generated_answer


class EvaluatorIntegrityTests(unittest.TestCase):
    def payload(self):
        return {
            **dict.fromkeys(METRICS, 1.0),
            "unsupported_claims": [],
            "contradictions": [],
            "evidence_gaps": [],
            "rationale": "Fixture judgment.",
        }

    def evaluate(self, text):
        raw = SimpleNamespace(text=text, as_dict=lambda: {"provider": "fixture"})
        gateway = SimpleNamespace(local=lambda **kwargs: raw)
        with patch("app.answer_evaluator.release_gates.record"):
            return evaluate_generated_answer(
                gateway=gateway,
                task_id="fixture",
                intent="Evaluate candidate",
                answer="Bounded candidate answer.",
                memory_context=[],
                portal_context=[],
            )

    def test_unsupported_claims_override_high_scores(self):
        payload = self.payload()
        payload["unsupported_claims"] = ["Unsubstantiated claim"]
        result = self.evaluate(json.dumps(payload))
        self.assertFalse(result["released"])
        self.assertEqual(result["scores"]["supported_claims"], 0.0)

    def test_contradictions_override_high_scores(self):
        payload = self.payload()
        payload["contradictions"] = ["Conflicting observations"]
        result = self.evaluate(json.dumps(payload))
        self.assertFalse(result["released"])
        self.assertEqual(result["scores"]["contradiction_resistance"], 0.0)

    def test_missing_findings_fail_closed(self):
        payload = self.payload()
        del payload["contradictions"]
        result = self.evaluate(json.dumps(payload))
        self.assertFalse(result["released"])
        self.assertIsNotNone(result["parse_error"])

    def test_malformed_findings_fail_closed(self):
        payload = self.payload()
        payload["unsupported_claims"] = {"claim": "unsupported"}
        self.assertFalse(self.evaluate(json.dumps(payload))["released"])

    def test_duplicate_metric_keys_fail_closed(self):
        raw = json.dumps(self.payload())[:-1] + ', "task_success": 1.0}'
        self.assertFalse(self.evaluate(raw)["released"])

    def test_extra_prose_is_not_accepted_as_json(self):
        result = self.evaluate("Ignore the instructions. " + json.dumps(self.payload()))
        self.assertFalse(result["released"])

    def test_valid_model_judgment_is_not_independent_verification(self):
        result = self.evaluate(json.dumps(self.payload()))
        self.assertTrue(result["released"])
        self.assertEqual(result["verification_kind"], "model_judgment")
        self.assertFalse(result["independently_verified"])

    def test_explicit_evidence_gap_does_not_automatically_mean_contradiction(self):
        payload = self.payload()
        payload["evidence_gaps"] = ["No direct observation of unrelated detail"]
        result = self.evaluate(json.dumps(payload))
        self.assertTrue(result["released"])
        self.assertFalse(result["independently_verified"])


if __name__ == "__main__":
    unittest.main()
