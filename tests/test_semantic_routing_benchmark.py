"""Tests for the synthetic semantic-routing evaluation boundary."""

import unittest
from unittest.mock import patch

from app.hyper_inference.channels import run_channel

from app.hyper_inference.router import AdaptiveInferenceRouter, _TASK_CAPABILITIES
from scripts.evaluate_semantic_routing import CASES, CORPORA, evaluate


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

    def test_lexical_classifier_on_all_three_first_party_corpora(self):
        for name, cases in CORPORA.items():
            with self.subTest(corpus=name):
                report = evaluate(corpus=name)
                self.assertEqual(report["lexical_exact_matches"], len(cases))
                self.assertEqual(report["lexical_false_positive_labels"], 0)
                self.assertEqual(report["lexical_false_negative_labels"], 0)
                self.assertFalse(report["production_quality_validated"])
                self.assertFalse(report["promotion_authorized"])

    def test_advisory_routing_composes_capabilities_and_abstains_without_evidence(self):
        router = AdaptiveInferenceRouter()
        for corpus, cases in CORPORA.items():
            for case_id, objective, expected in cases:
                with self.subTest(corpus=corpus, case=case_id):
                    result = router.route(objective=objective, agent_id="a01")
                    self.assertEqual(set(result.conclusion["task_classes"]) - {"unknown"}, set(expected))
                    self.assertEqual(
                        set(result.required_capabilities),
                        {capability for label in expected for capability in _TASK_CAPABILITIES[label]},
                    )
                    self.assertLessEqual(len(result.channels_selected), router.max_parallel)
                    self.assertFalse(result.receipts)
                    self.assertFalse(result.executed_external_action)
                    self.assertTrue(result.escalation["required"])
                    self.assertFalse(result.conclusion["verified"])


    def test_empty_evidence_route_avoids_thread_pool_without_dropping_channels(self):
        router = AdaptiveInferenceRouter()
        channels = ["channel.direct", "channel.retrieval-grounded"]
        task = {"objective": "Assess risk", "evidence": [], "hypotheses": []}
        expected = [run_channel(channel, task).as_dict() for channel in channels]
        with patch("app.hyper_inference.router.ThreadPoolExecutor",
                   side_effect=AssertionError("no useful parallel work")):
            actual = router._run_generators(channels, task)
            self.assertEqual([result.as_dict() for result in actual], expected)
            result = router.route(objective=task["objective"], agent_id="a01")
            self.assertEqual(list(result.channels_selected), channels)
            self.assertFalse(result.conclusion["verified"])
            self.assertTrue(result.escalation["required"])

            # Preserve per-channel failure containment in both directions.
            for failing in channels:
                def injected(channel, payload):
                    if channel == failing:
                        raise ValueError("injected")
                    return run_channel(channel, payload)

                with patch("app.hyper_inference.router.run_channel", side_effect=injected):
                    actual = router._run_generators(channels, task)
                self.assertEqual([result.channel_id for result in actual], channels)
                self.assertEqual(actual[channels.index(failing)].result, {"error": "ValueError"})
                self.assertEqual(actual[1 - channels.index(failing)].as_dict(),
                                 expected[1 - channels.index(failing)])

    def test_typed_constraint_composition_verifies_only_supplied_assignment(self):
        router = AdaptiveInferenceRouter()
        problem = {
            "variables": ["a", "b"],
            "domains": {"a": [1, 2], "b": [1, 2]},
            "constraints": [{"vars": ["a", "b"], "type": "lt"}],
        }
        result = router.route(objective="Assign a before b", agent_id="a01", constraint_problem=problem)
        self.assertTrue(result.conclusion["verified"])
        self.assertEqual(result.conclusion["best_result"]["assignment"], {"a": 1, "b": 2})
        self.assertFalse(result.conclusion["external_truth_verified"])
        self.assertFalse(result.executed_external_action)
        bad = router.route(objective="Assign a before b", agent_id="a01",
                           constraint_problem=problem, candidate_assignment={"a": 2, "b": 1})
        self.assertFalse(bad.conclusion["verified"])
        self.assertTrue(bad.escalation["required"])
        self.assertFalse(bad.executed_external_action)


if __name__ == "__main__":
    unittest.main()
