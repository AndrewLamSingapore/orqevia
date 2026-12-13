"""Regression coverage for bounded numerical and simulation inference."""

import unittest

from app.hyper_inference.channels import run_channel
from app.hyper_inference.engines import run_engine


class NumericalInferenceAuditTests(unittest.TestCase):
    def test_impossible_bayesian_observation_is_undefined(self):
        result = run_engine(
            "reasoning.bayesian",
            {
                "prior": 0.5,
                "likelihood_positive": 0.0,
                "likelihood_negative": 0.0,
                "evidence_observed": True,
            },
        )
        self.assertFalse(result.ok)
        self.assertIsNone(result.conclusion["posterior"])

    def test_bayesian_observation_requires_boolean(self):
        with self.assertRaises(ValueError):
            run_engine(
                "reasoning.bayesian",
                {
                    "prior": 0.5,
                    "likelihood_positive": 0.5,
                    "likelihood_negative": 0.5,
                    "evidence_observed": "false",
                },
            )

    def test_nonfinite_probability_values_rejected(self):
        with self.assertRaises(ValueError):
            run_engine("reasoning.probabilistic", {"values": [1, float("nan")]})

    def test_nonfinite_spatial_coordinates_rejected(self):
        with self.assertRaises(ValueError):
            run_engine(
                "reasoning.spatial",
                {
                    "points": {"a": [0, 0], "b": [float("inf"), 0]},
                    "relation": {"a": "a", "b": "b"},
                },
            )

    def test_negative_spatial_threshold_rejected(self):
        with self.assertRaises(ValueError):
            run_engine(
                "reasoning.spatial",
                {
                    "points": {"a": [0, 0], "b": [1, 0]},
                    "relation": {"a": "a", "b": "b", "threshold": -1},
                },
            )

    def test_nonfinite_strategy_gain_rejected(self):
        with self.assertRaises(ValueError):
            run_engine(
                "reasoning.meta",
                {"objective": "test", "strategies": [{"name": "bad", "expected_information_gain": float("nan")}]},
            )

    def test_simulation_trial_limit(self):
        with self.assertRaises(ValueError):
            run_channel("channel.simulation-driven", {"scenarios": [{"trials": 10001}]})

    def test_simulation_probability_limit(self):
        with self.assertRaises(ValueError):
            run_channel("channel.simulation-driven", {"scenarios": [{"base_probability": 1.1}]})

    def test_simulation_completion_is_not_real_world_confidence(self):
        result = run_channel("channel.simulation-driven", {"scenarios": [{"trials": 2}]})
        self.assertTrue(result.ok)
        self.assertTrue(result.result["synthetic_only"])
        self.assertEqual(result.confidence, 0.0)

    def test_graph_node_limit(self):
        with self.assertRaises(ValueError):
            run_channel(
                "channel.graph-search",
                {"graph": {str(i): [] for i in range(10001)}, "start": "0", "goal": "1"},
            )


if __name__ == "__main__":
    unittest.main()
