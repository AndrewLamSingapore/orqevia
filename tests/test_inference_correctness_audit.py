"""Regression tests for the inference correctness audit; no live providers."""

import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from app.evaluation import evaluate
from app.hyper_inference.channels import ChannelResult, run_channel
from app.hyper_inference.router import AdaptiveInferenceRouter
from app.answer_evaluator import METRICS, evaluate_generated_answer


class InferenceCorrectnessAuditTests(unittest.TestCase):
    def test_empty_answer_cannot_score(self):
        self.assertEqual(evaluate(answer="  ")["score"], 0.0)

    def test_missing_evidence_is_not_perfect_coverage(self):
        result = evaluate(answer="unsupported assertion")
        self.assertEqual(result["groundedness"], 0.0)
        self.assertEqual(result["completeness"], 0.0)

    def test_confidence_alone_never_verifies(self):
        result = run_channel(
            "channel.verifier-guided",
            {
                "candidate": {"proposition": "unproven", "confidence": 1.0},
            },
        )
        self.assertFalse(result.ok)
        self.assertFalse(result.result["candidate_verified"])
        self.assertNotIn("verified_result", result.result)

    def test_unsatisfiable_constraints_do_not_verify(self):
        result = run_channel(
            "channel.verifier-guided",
            {
                "candidate": {"assignment": {"x": 2, "y": 1}},
                "constraints": {
                    "variables": ["x", "y"],
                    "domains": {"x": [2], "y": [1]},
                    "constraints": [{"vars": ["x", "y"], "type": "lt"}],
                },
            },
        )
        self.assertFalse(result.ok)
        self.assertNotIn("verified_result", result.result)

    def test_satisfiable_constraints_do_not_verify_wrong_assignment(self):
        task = {
            "candidate": {"assignment": {"x": 2, "y": 1}},
            "constraints": {
                "variables": ["x", "y"],
                "domains": {"x": [1, 2], "y": [1, 2]},
                "constraints": [{"vars": ["x", "y"], "type": "lt"}],
            },
        }
        result = run_channel("channel.verifier-guided", task)
        self.assertTrue(result.result["constraint_check"]["satisfiable"])
        self.assertFalse(result.result["candidate_verified"])
        task["candidate"]["assignment"] = {"x": 1, "y": 2}
        result = run_channel("channel.verifier-guided", task)
        self.assertTrue(result.result["candidate_verified"])

    def test_cyclic_tree_is_bounded(self):
        result = run_channel(
            "channel.tree-search",
            {
                "root": "a",
                "goal": "missing",
                "children": {"a": [{"id": "a", "score": 1}]},
                "max_nodes": 3,
            },
        )
        self.assertFalse(result.ok)

    def test_failed_or_contradicted_channels_cannot_win(self):
        rows = [
            ChannelResult("failed", False, {"bad": True}, 1.0),
            ChannelResult("contested", True, {"bad": True}, 0.99, contradictions=("conflict",)),
            ChannelResult("nan", True, {"bad": True}, float("nan")),
            ChannelResult("valid", True, {"good": True}, 0.4),
        ]
        self.assertEqual(AdaptiveInferenceRouter._best_result(rows), {"good": True})
        self.assertEqual(AdaptiveInferenceRouter._best_confidence(rows), 0.4)

    def test_router_does_not_claim_independent_verification(self):
        result = AdaptiveInferenceRouter().route(objective="explain the result", agent_id="a01")
        self.assertFalse(result.conclusion["verified"])

    def _evaluate_answer(self, scores, answer):
        raw = SimpleNamespace(text=json.dumps(scores), as_dict=lambda: {})
        gateway = SimpleNamespace(local=lambda **kwargs: raw)
        with patch("app.answer_evaluator.release_gates.record"):
            return evaluate_generated_answer(
                gateway=gateway,
                task_id="audit-test",
                intent="test",
                answer=answer,
                memory_context=[],
                portal_context=[],
            )

    def test_nonfinite_evaluator_metric_fails_closed(self):
        scores = dict.fromkeys(METRICS, 1.0)
        scores["supported_claims"] = float("nan")
        result = self._evaluate_answer(scores, "candidate")
        self.assertFalse(result["released"])
        self.assertIsNotNone(result["parse_error"])

    def test_empty_answer_is_withheld_even_with_perfect_judge(self):
        result = self._evaluate_answer(dict.fromkeys(METRICS, 1.0), "")
        self.assertFalse(result["released"])
        self.assertEqual(result["score"], 0.0)


if __name__ == "__main__":
    unittest.main()
