"""Regression coverage for bounded numerical and simulation inference."""

import unittest
import math
import sys
from fractions import Fraction
from itertools import product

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

    def test_bayesian_strict_numeric_fields(self):
        for field, value in product(
            ("prior", "likelihood_positive", "likelihood_negative"),
            (True, False, "0.5", None, [], {}, float("nan"), float("inf"), -0.01, 1.01, 10**500),
        ):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                data = {"prior": 0.5, "likelihood_positive": 0.7,
                        "likelihood_negative": 0.2, "evidence_observed": True}
                data[field] = value
                run_engine("reasoning.bayesian", data)

    def test_bayesian_against_exact_fraction_oracle(self):
        probabilities = [0, 0.25, 0.5, 0.75, 1]
        for prior, positive, negative, observed in product(
            probabilities, probabilities, probabilities, (False, True)
        ):
            with self.subTest(prior=prior, positive=positive, negative=negative, observed=observed):
                a, b, c = map(Fraction, (prior, positive, negative))
                if not observed:
                    b, c = 1 - b, 1 - c
                numerator = a * b
                denominator = numerator + (1 - a) * c
                expected = round(float(numerator / denominator), 4) if denominator else None
                result = run_engine("reasoning.bayesian", {
                    "prior": prior, "likelihood_positive": positive,
                    "likelihood_negative": negative, "evidence_observed": observed,
                })
                self.assertEqual(result.conclusion["posterior"], expected)
                self.assertEqual(result.ok, expected is not None)
                self.assertFalse(result.grants_authority)

    def test_meta_rejects_invalid_availability_and_scoring_fields(self):
        invalid = {
            "available": ["false", "true", 0, 1, None, [], {}, 0.1],
            "cost": [True, False, "1", None, float("inf"), 0, -1, 10**500, 5e-324],
            "expected_information_gain": [True, False, "0.5", None, float("nan"), 1.2, -1, 10**500],
        }
        for field, values in invalid.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    strategy = {"name": "x", "available": True, "expected_information_gain": 0.9, "cost": 1}
                    strategy[field] = value
                    run_engine("reasoning.meta", {"objective": "fixture", "strategies": [strategy]})

    def test_meta_availability_selection_against_gain_cost_oracle(self):
        for a, b, available in product([0, 0.25, 0.5, 1], [0, 0.25, 0.5, 1], [True, False, None]):
            with self.subTest(a=a, b=b, available=available):
                first = {"name": "a", "expected_information_gain": a, "cost": 1}
                if available is not None:
                    first["available"] = available
                second = {"name": "b", "expected_information_gain": b, "cost": 2}
                result = run_engine("reasoning.meta", {"objective": "fixture", "strategies": [first, second]})
                expected = "a" if available is not False and a >= b / 2 else "b"
                self.assertEqual(result.conclusion["selected_strategy"]["name"], expected)
                self.assertFalse(result.grants_authority)
        result = run_engine("reasoning.meta", {
            "objective": "fixture",
            "strategies": [{"name": "disabled", "available": False, "cost": "irrelevant"}],
        })
        self.assertIsNone(result.conclusion["selected_strategy"])

    def test_bayesian_extreme_valid_probabilities_against_exact_oracle(self):
        probabilities = [0, 5e-324, 1e-323, 1e-310, sys.float_info.min,
                         1e-10, .25, .5, .75, math.nextafter(1, 0), 1]
        for prior, positive, negative, observed in product(
            probabilities, probabilities, probabilities, (False, True)
        ):
            with self.subTest(prior=prior, positive=positive, negative=negative, observed=observed):
                p, a, b = map(Fraction, (prior, positive, negative))
                if not observed:
                    a, b = 1 - a, 1 - b
                numerator = p * a
                denominator = numerator + (1 - p) * b
                expected = round(float(numerator / denominator), 4) if denominator else None
                result = run_engine("reasoning.bayesian", {
                    "prior": prior, "likelihood_positive": positive,
                    "likelihood_negative": negative, "evidence_observed": observed,
                })
                self.assertEqual(result.conclusion["posterior"], expected)
                self.assertEqual(result.ok, expected is not None)
                self.assertFalse(result.grants_authority)

    def test_meta_rejects_ambiguous_strategy_identity_and_requirements(self):
        invalid = [
            None, 1, "strategy", {"x": {"available": True}},
            [{"available": True}], [{"name": False, "available": True}],
            [{"name": " "},], [{"name": " x"}],
            [{"name": "x"}, {"name": "x", "available": False}],
            [{"name": "x", "requires": "read"}], [{"name": "x", "requires": [{}]}],
            [{"name": "x", "requires": ["a", "a"]}],
        ]
        for strategies in invalid:
            with self.subTest(strategies=strategies), self.assertRaises(ValueError):
                run_engine("reasoning.meta", {"objective": "test", "strategies": strategies})

    def test_meta_selects_using_unrounded_scores(self):
        result = run_engine("reasoning.meta", {"objective": "test", "strategies": [
            {"name": "a", "expected_information_gain": .100041},
            {"name": "z", "expected_information_gain": .100049},
        ]})
        self.assertEqual(result.conclusion["selected_strategy"]["name"], "z")
        self.assertEqual(result.conclusion["selected_strategy"]["score"], .1)


if __name__ == "__main__":
    unittest.main()
