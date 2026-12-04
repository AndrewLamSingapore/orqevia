import unittest
from unittest.mock import patch

from scripts.public_execution_lab import execute, render


class PublicExecutionLabTests(unittest.TestCase):
    def test_real_sdk_receipt_without_network(self):
        with patch("socket.socket", side_effect=AssertionError("network forbidden")):
            data = execute("800", "70")
        self.assertEqual(data["result"], {"quantity": 800, "units_per_batch": 70,
                                          "batches": 12, "unused_capacity": 40})
        self.assertEqual(data["receipt_check"]["verdict"], "VALID")
        self.assertEqual(data["ledger_check"]["verdict"], "VALID")
        self.assertEqual(data["ledger_check"]["events"], 5)
        self.assertEqual(data["tampered_receipt_check"]["verdict"], "INVALID")
        self.assertEqual(data["receipt"]["envelope"]["verification"]["state"], "PARTIAL")
        self.assertIsNone(data["receipt"]["signature"])

    def test_changed_inputs_and_bounds(self):
        self.assertEqual(execute("100000", "1")["result"]["batches"], 100000)
        self.assertEqual(execute("1", "100000")["result"]["unused_capacity"], 99999)
        for invalid in ("", "0", "-1", "1.2", "100001", "1e3", "abc"):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                execute(invalid, "10")

    def test_html_escaping_and_result(self):
        result = render("800", "70", run=True).decode()
        self.assertIn("12 batches", result)
        self.assertIn("Modified receipt: INVALID", result)
        malicious = render("<script>alert(1)</script>", "70", run=True).decode()
        self.assertNotIn("<script>", malicious)
        self.assertIn("&lt;script&gt;", malicious)


if __name__ == "__main__":
    unittest.main()
