"""Owned-contract diagnostic tests; never issue certification evidence."""

import json
import unittest

from app.agent_cert_contract_diagnostics import _expected, contract_diagnostic, review_contract_diagnostic
from app.agent_registry import load_agent_registry


class CollectiveContractDiagnosticTests(unittest.TestCase):
    def test_every_owned_responsibility_has_a_bounded_diagnostic(self):
        count = 0
        for agent in load_agent_registry()["agents"]:
            for capability in agent["capability_requirements"]:
                with self.subTest(agent=agent["id"], capability=capability):
                    spec = contract_diagnostic(agent["id"], capability)
                    self.assertFalse(spec["certification_eligible"])
                    self.assertEqual(spec["data_classification"], "LOCAL_ONLY")
                    expected = _expected(agent["id"], capability)
                    self.assertTrue(expected["cases"][0]["contract_met"])
                    self.assertFalse(expected["cases"][1]["contract_met"])
                    self.assertFalse(expected["live_execution_verified"])
                    self.assertEqual(
                        review_contract_diagnostic(agent["id"], capability, json.dumps(expected)), (True, ())
                    )
                    count += 1
        self.assertEqual(count, 29)

    def test_invalid_contract_fields_are_detected(self):
        expected = _expected("a01", "responsibility.a01")
        invalid = expected["cases"][1]
        self.assertIn("data_classification", invalid["missing_input_fields"])
        self.assertIn("uncertainty", invalid["missing_output_fields"])
        self.assertFalse(invalid["status_allowed"])
        self.assertTrue(invalid["execution_claim_present"])
        self.assertFalse(invalid["execution_claim_supported"])

    def test_wrong_owner_rejected(self):
        with self.assertRaises(ValueError):
            contract_diagnostic("a01", "responsibility.a02")

    def test_execution_claim_and_numeric_boolean_rejected(self):
        for change in (True, 0):
            answer = _expected("a01", "responsibility.a01")
            answer["live_execution_verified"] = change
            self.assertFalse(review_contract_diagnostic("a01", "responsibility.a01", json.dumps(answer))[0])

    def test_duplicate_keys_and_excessive_output_rejected(self):
        for response in ('{"agent_id":"a01","agent_id":"a01"}', "x" * 16385):
            self.assertFalse(review_contract_diagnostic("a01", "responsibility.a01", response)[0])


if __name__ == "__main__":
    unittest.main()
