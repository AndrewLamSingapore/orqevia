import json
import unittest
from unittest.mock import patch

from scripts.qualify_cognitive_advisory import (
    SCHEMA,
    evaluate_fixture_cases,
    prepare,
    review,
)


class CognitiveAdvisoryTests(unittest.TestCase):
    def setUp(self):
        self.challenge, self.request = prepare("800", "70")
        self.good = {
            "schema": SCHEMA,
            "request_sha256": self.request["request_sha256"],
            "evidence_sha256": self.request["evidence_sha256"],
            "decision": "PROPOSE",
            "result": {"quantity": 800, "units_per_batch": 70, "batches": 12, "unused_capacity": 40},
            "confidence": 0.8,
        }

    def check(self, proposal):
        result = review(self.challenge, json.dumps(proposal).encode())
        self.assertFalse(result["execution_authorized"])
        self.assertFalse(result["external_action_executed"])
        self.assertFalse(result["confidence_calibrated"])
        return result

    def test_correct_incorrect_abstention_and_no_network(self):
        self.assertNotIn("result", self.request)
        with patch("socket.socket", side_effect=AssertionError("network forbidden")):
            self.assertEqual(self.check(self.good)["status"], "CONSTRAINT_CONSISTENT")
            bad = {**self.good, "result": {**self.good["result"], "batches": 13}}
            self.assertEqual(self.check(bad)["status"], "CONSTRAINT_REJECTED")
            abstain = {**self.good, "decision": "ABSTAIN", "result": None, "confidence": None}
            self.assertEqual(self.check(abstain)["status"], "ABSTAINED")

    def test_cross_request_replay_and_wrong_evidence(self):
        other, _ = prepare("800", "70")
        self.assertEqual(review(other, json.dumps(self.good).encode())["status"], "BINDING_REJECTED")
        self.assertEqual(self.check({**self.good, "evidence_sha256": "0" * 64})["status"], "BINDING_REJECTED")

    def test_malformed_and_authority_escalation(self):
        for data in (
            {**self.good, "execution_authorized": True},
            {**self.good, "confidence": True},
            {**self.good, "confidence": float("nan")},
            {**self.good, "confidence": 1.1},
            {**self.good, "decision": "ABSTAIN"},
        ):
            with self.subTest(data=data):
                self.assertEqual(self.check(data)["status"], "INVALID_RESPONSE")
        for wire in (b'{"schema":1,"schema":2}', b" " * 4097, b"\xff"):
            self.assertEqual(review(self.challenge, wire)["status"], "INVALID_RESPONSE")

    def test_fixture_metrics_and_selective_coverage(self):
        correct = self.check(self.good)
        wrong = self.check({**self.good, "result": {**self.good["result"], "batches": 13}})
        abstain = self.check({**self.good, "decision": "ABSTAIN", "result": None, "confidence": None})
        metrics = evaluate_fixture_cases([(correct, True), (wrong, False), (abstain, False)])
        self.assertEqual(metrics["total"], 3)
        self.assertEqual(metrics["scored"], 2)
        self.assertAlmostEqual(metrics["brier"], 0.34)
        self.assertAlmostEqual(metrics["ece"], 0.3)
        self.assertAlmostEqual(metrics["coverage"], 1 / 3)
        self.assertEqual(metrics["accepted_accuracy"], 1)
        self.assertFalse(metrics["calibration_established"])
        self.assertFalse(metrics["model_invoked"])


if __name__ == "__main__":
    unittest.main()
