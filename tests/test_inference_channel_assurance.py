"""Regression tests for inference result scope and temporal consistency."""

import unittest

from app.hyper_inference.channels import run_channel
from app.hyper_inference.engines import run_engine


class InferenceChannelAssuranceTests(unittest.TestCase):
    def test_strategy_is_not_a_solved_inference(self):
        result = run_channel("channel.direct", {"objective": "explain an unknown outcome"})
        self.assertTrue(result.result["planning_only"])
        self.assertEqual(result.confidence, 0.0)

    def test_lexical_match_is_not_verified_evidence(self):
        result = run_channel(
            "channel.retrieval-grounded",
            {"objective": "battery failure", "evidence": [{"text": "battery failure"}]},
        )
        self.assertTrue(result.result["lexical_matches_only"])
        self.assertEqual(result.confidence, 0.0)

    def test_refinement_is_only_a_proposed_strategy(self):
        result = run_channel(
            "channel.sequential-refinement",
            {"hypotheses": [{"id": "h", "proposition": "candidate", "prior": 0.9}]},
        )
        self.assertFalse(result.result["evidence_updated"])
        self.assertEqual(result.confidence, 0.0)

    def test_counterfactual_requires_causal_model_for_indirect_effect(self):
        result = run_engine(
            "reasoning.counterfactual",
            {"world": {"a": 1, "b": 2}, "intervention": {"a": 3}, "query": "b"},
        )
        self.assertFalse(result.ok)
        self.assertFalse(result.conclusion["causal_effect_established"])
        self.assertEqual(result.confidence, 0.0)

    def test_counterfactual_direct_assignment_is_not_causal_certification(self):
        result = run_engine(
            "reasoning.counterfactual",
            {"world": {"a": 1}, "intervention": {"a": 3}, "query": "a"},
        )
        self.assertTrue(result.conclusion["direct_assignment_only"])
        self.assertFalse(result.conclusion["causal_effect_established"])

    def test_temporal_cycle_without_timestamps(self):
        result = run_engine(
            "reasoning.temporal",
            {"events": [{"id": "a", "before": "b"}, {"id": "b", "before": "a"}]},
        )
        self.assertFalse(result.conclusion["consistent"])
        self.assertIn("temporal_order_cycle", result.uncertainties)

    def test_temporal_missing_timestamps_are_not_verified(self):
        result = run_engine("reasoning.temporal", {"events": [{"id": "a"}]})
        self.assertIsNone(result.conclusion["consistent"])
        self.assertEqual(result.confidence, 0.0)

    def test_temporal_transitive_order_detects_conflict(self):
        result = run_engine(
            "reasoning.temporal",
            {
                "events": [
                    {"id": "a", "at": 5, "before": "b"},
                    {"id": "b", "before": "c"},
                    {"id": "c", "at": 3},
                ]
            },
        )
        self.assertFalse(result.conclusion["consistent"])

    def test_temporal_unknown_event_reference(self):
        with self.assertRaises(ValueError):
            run_engine("reasoning.temporal", {"events": [{"id": "a", "before": "missing"}]})


if __name__ == "__main__":
    unittest.main()
