"""Shared inference primitives preserve both public contracts."""

import unittest

from app.general_intelligence import ClaimKind, deduce, induce, summarize_induction
from app.hyper_inference.channels import run_channel
from app.hyper_inference.engines import run_engine


class SharedInferenceTests(unittest.TestCase):
    def test_deduction_validity_agrees_for_all_rule_inputs(self):
        for rule in ("modus_ponens", "modus_tollens", "affirming_consequent", "denying_antecedent"):
            for antecedent in (True, False, None):
                for consequent in (True, False, None):
                    general = deduce(
                        antecedent="P",
                        consequent="Q",
                        antecedent_true=antecedent,
                        consequent_true=consequent,
                        requested_rule=rule,
                    )
                    hyper = run_engine(
                        "reasoning.deductive",
                        {
                            "antecedent": "P",
                            "consequent": "Q",
                            "antecedent_true": antecedent,
                            "consequent_true": consequent,
                            "rule": rule,
                        },
                    )
                    self.assertEqual(general.valid, hyper.conclusion["valid"])

    def test_negation_format_is_backward_compatible(self):
        general = deduce(antecedent="P", consequent="Q", consequent_true=False, requested_rule="modus_tollens")
        hyper = run_engine(
            "reasoning.deductive",
            {"antecedent": "P", "consequent": "Q", "consequent_true": False, "rule": "modus_tollens"},
        )
        self.assertEqual(general.conclusion, "not P")
        self.assertEqual(hyper.conclusion["conclusion"], "not (P)")

    def test_nonboolean_evidence_flag_does_not_verify_premise(self):
        result = run_engine(
            "reasoning.deductive",
            {
                "antecedent": "P",
                "consequent": "Q",
                "antecedent_true": True,
                "rule": "modus_ponens",
                "premise_evidence": "false",
            },
        )
        self.assertFalse(result.conclusion["premise_verified"])
        self.assertEqual(result.conclusion["confidence_kind"], "formal_rule_validity")

    def test_direct_channel_does_not_coerce_premise_evidence(self):
        result = run_channel(
            "channel.direct",
            {
                "antecedent": "P",
                "consequent": "Q",
                "antecedent_true": True,
                "rule": "modus_ponens",
                "premise_evidence": "false",
            },
        )
        self.assertFalse(result.result["premise_verified"])

    def test_induction_parity_preserves_counterexamples_and_unknowns(self):
        observations = [(True, "a"), (False, "b"), (None, None)]
        general = induce("p", observations)
        hyper = run_engine(
            "reasoning.inductive",
            {"proposition": "p", "observations": [{"supports": v, "group": g} for v, g in observations]},
        )
        self.assertEqual(general.support, hyper.conclusion["support"])
        self.assertEqual(general.counterexamples, hyper.conclusion["counterexamples"])
        self.assertEqual(general.uncertainty, hyper.uncertainties)
        self.assertIn("insufficient_sample", hyper.uncertainties)

    def test_missing_groups_are_not_independent_distributions(self):
        result = summarize_induction([(True, "a"), (True, None), (True, "")])
        self.assertEqual(result["distribution_count"], 1)
        self.assertIn("distribution_coverage", result["uncertainties"])

    def test_unknown_observations_do_not_create_hypothesis(self):
        self.assertEqual(induce("p", [(None, "a")]).kind, ClaimKind.UNKNOWN)

    def test_invalid_polarity_and_unbounded_observations_rejected(self):
        with self.assertRaises(ValueError):
            summarize_induction([("false", "a")])
        with self.assertRaises(ValueError):
            summarize_induction((True, "a") for _ in range(10001))


if __name__ == "__main__":
    unittest.main()
