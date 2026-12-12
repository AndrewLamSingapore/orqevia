"""Regression tests for deterministic reasoning and solver resource limits."""

import unittest

from app.hyper_inference.engines import run_engine


class InferenceEngineCorrectnessTests(unittest.TestCase):
    def test_modus_tollens_negates_antecedent(self):
        result = run_engine(
            "reasoning.deductive",
            {
                "antecedent": "P",
                "consequent": "Q",
                "consequent_true": False,
                "rule": "modus_tollens",
            },
        )
        self.assertTrue(result.conclusion["valid"])
        self.assertEqual(result.conclusion["conclusion"], "not (P)")

    def test_causal_self_relation_not_implied(self):
        result = run_engine(
            "reasoning.causal",
            {
                "model": {"nodes": ["A"], "edges": []},
                "claim": {"cause": "A", "effect": "A"},
            },
        )
        self.assertFalse(result.conclusion["consistent"])

    def test_causal_cycle_terminates(self):
        result = run_engine(
            "reasoning.causal",
            {
                "model": {"nodes": ["A", "B", "C"], "edges": [["A", "B"], ["B", "A"]]},
                "claim": {"cause": "A", "effect": "C"},
            },
        )
        self.assertEqual(result.conclusion["relation"], "absent")

    def test_causal_unknown_node_rejected(self):
        with self.assertRaises(ValueError):
            run_engine(
                "reasoning.causal",
                {
                    "model": {"nodes": ["A"], "edges": []},
                    "claim": {"cause": "A", "effect": "unknown"},
                },
            )

    def test_constraint_unknown_variable_rejected(self):
        with self.assertRaises(ValueError):
            run_engine(
                "reasoning.constraint",
                {
                    "variables": ["x"],
                    "domains": {"x": [1]},
                    "constraints": [{"vars": ["x", "unknown"], "type": "eq"}],
                },
            )

    def test_constraint_exhaustion_is_not_unsatisfiable(self):
        result = run_engine(
            "reasoning.constraint",
            {
                "variables": ["x", "y"],
                "domains": {"x": [1, 2], "y": [1, 2]},
                "constraints": [{"vars": ["x", "y"], "type": "lt"}],
                "max_nodes": 1,
            },
        )
        self.assertFalse(result.ok)
        self.assertIsNone(result.conclusion["satisfiable"])
        self.assertIn("search_budget_exhausted", result.uncertainties)

    def test_constraint_budget_cannot_be_disabled(self):
        with self.assertRaises(ValueError):
            run_engine(
                "reasoning.constraint",
                {
                    "variables": ["x"],
                    "domains": {"x": [1]},
                    "constraints": [],
                    "max_nodes": 10001,
                },
            )


if __name__ == "__main__":
    unittest.main()
