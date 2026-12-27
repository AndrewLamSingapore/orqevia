import unittest
from scripts.hosted_demo_adapter import run_demo


class HostedDemoTests(unittest.TestCase):
    def test_actual_evidence(self):
        data = run_demo("800", "70")
        self.assertEqual(data["result"]["batches"], 12)
        self.assertEqual(data["result"]["unused_capacity"], 40)
        self.assertEqual(data["receipt_check"]["verdict"], "VALID")
        self.assertEqual(data["tampered_receipt_check"]["verdict"], "INVALID")
        self.assertIsNone(data["receipt"]["signature"])

    def test_invalid_input(self):
        for value in ("0", "100001", "1.5", "", "x" * 1000, None):
            with self.assertRaises(ValueError):
                run_demo(value, "70")
