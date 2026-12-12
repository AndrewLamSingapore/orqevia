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

    def evaluate(self, text, **overrides):
        raw = SimpleNamespace(text=text, as_dict=lambda: {"provider": "fixture"})
        gateway = SimpleNamespace(local=lambda **kwargs: raw)
        arguments = {
            "gateway": gateway,
            "task_id": "fixture",
            "intent": "Evaluate candidate",
            "answer": "Bounded candidate answer.",
            "memory_context": [],
            "portal_context": [],
        }
        arguments.update(overrides)
        with patch("app.answer_evaluator.release_gates.record"):
            return evaluate_generated_answer(**arguments)

    def test_oversized_answer_is_withheld_without_model_call(self):
        with patch("app.answer_evaluator.release_gates.record"):
            from unittest.mock import Mock

            gateway = Mock()
            result = self.evaluate(json.dumps(self.payload()), answer="x" * 14001, gateway=gateway)
            gateway.local.assert_not_called()
        self.assertFalse(result["released"])
        self.assertFalse(result["complete_input_within_budget"])
        self.assertEqual(result["evaluation_error"], "evaluation_input_budget_exceeded")

    def test_oversized_intent_and_evidence_are_not_silently_truncated(self):
        for changes in (
            {"intent": "x" * 4001},
            {"memory_context": [{}] * 9},
            {"portal_context": [{"text": "x" * 18001}]},
        ):
            with self.subTest(changes=list(changes)):
                result = self.evaluate(json.dumps(self.payload()), **changes)
                self.assertFalse(result["released"])
                self.assertEqual(result["evaluation_error"], "evaluation_input_budget_exceeded")

    def test_malformed_inputs_are_withheld_without_model_call(self):
        from unittest.mock import Mock

        cyclic = {}
        cyclic["self"] = cyclic
        for changes in (
            {"memory_context": [{"value": float("nan")}]},
            {"portal_context": [{"value": object()}]},
            {"memory_context": [cyclic]},
            {"memory_context": [None]},
            {"portal_context": "not evidence"},
            {"required_terms": [1]},
            {"answer": None},
            {"consequential": "false"},
        ):
            with self.subTest(fields=list(changes)):
                gateway = Mock()
                result = self.evaluate(json.dumps(self.payload()), gateway=gateway, **changes)
                gateway.local.assert_not_called()
                self.assertFalse(result["released"])
                self.assertFalse(result["complete_input_within_budget"])
                self.assertEqual(result["evaluation_error"], "invalid_evaluation_input")
                self.assertEqual(result["score"], 0.0)
                self.assertEqual(result["evaluation_compute"], {})

    def test_evaluator_outage_is_explicitly_withheld(self):
        from unittest.mock import Mock

        gateway = Mock()
        gateway.local.side_effect = RuntimeError("fixture failure")
        result = self.evaluate("", gateway=gateway)
        self.assertFalse(result["released"])
        self.assertEqual(result["score"], 0.0)
        self.assertEqual(result["evaluation_error"], "evaluator_unavailable")
        self.assertEqual(result["evaluation_compute"], {})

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
