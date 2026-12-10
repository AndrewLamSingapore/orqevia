import copy
import unittest
from unittest.mock import patch

from scripts.cognitive_fabric_lab import reconcile, valid_capacity
from scripts.public_execution_lab import execute


class CognitiveFabricLabTests(unittest.TestCase):
    def setUp(self):
        self.correct = {"quantity": 800, "units_per_batch": 70,
                        "batches": 12, "unused_capacity": 40}

    def test_matching_proposal_never_grants_authority(self):
        with patch("socket.socket", side_effect=AssertionError("network forbidden")):
            result = reconcile("800", "70", self.correct)
        self.assertEqual(result["status"], "CONSTRAINT_CONSISTENT")
        self.assertEqual(result["result"], self.correct)
        self.assertEqual(result["evidence_state"], "PARTIAL")
        self.assertEqual(result["receipt_integrity"], "VALID")
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["model_invoked"])

    def test_incorrect_and_malformed_proposals(self):
        for proposal in (
            {**self.correct, "batches": 13, "unused_capacity": 110},
            {**self.correct, "quantity": 801},
            {**self.correct, "unused_capacity": 40.0},
            {**self.correct, "batches": True},
            {**self.correct, "authorization": True},
            {},
            ["unexpected"],
        ):
            with self.subTest(proposal=proposal):
                result = reconcile("800", "70", proposal)
                self.assertEqual(result["status"], "PROPOSAL_REJECTED")
                self.assertFalse(result["execution_authorized"])

    def test_no_proposal_is_not_neural_evidence(self):
        result = reconcile("800", "70")
        self.assertEqual(result["status"], "NO_PROPOSAL")
        self.assertFalse(result["model_invoked"])

    def test_tampering_and_detached_result(self):
        original = execute("800", "70")
        for target in ("receipt", "result", "ledger_check"):
            data = copy.deepcopy(original)
            if target == "receipt":
                data["receipt"]["envelope"]["observations"][0]["value"]["batches"] = 13
            elif target == "result":
                data["result"]["batches"] = 13
            else:
                data["ledger_check"]["verdict"] = "INVALID"
            with self.subTest(target=target), patch(
                "scripts.cognitive_fabric_lab.execute", return_value=data
            ):
                result = reconcile("800", "70", self.correct)
                self.assertEqual(result["status"], "EVIDENCE_REJECTED")
                self.assertIsNone(result["result"])
                self.assertFalse(result["execution_authorized"])

    def test_capacity_boundaries(self):
        for q, u in ((1, 100000), (100000, 1), (100, 10), (101, 10)):
            result = reconcile(str(q), str(u))
            self.assertTrue(valid_capacity(result["result"], q, u))
        with self.assertRaises(ValueError):
            reconcile("0", "70")


if __name__ == "__main__":
    unittest.main()
