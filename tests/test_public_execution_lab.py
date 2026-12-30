import contextlib
import io
import unittest
from unittest.mock import patch

from scripts.public_execution_lab import Handler, LoopbackHTTPServer, execute, main, objective_inputs, render


class PublicExecutionLabTests(unittest.TestCase):
    def test_loopback_bind_does_not_require_reverse_dns(self):
        with patch("socket.getfqdn", side_effect=AssertionError("DNS forbidden")):
            with LoopbackHTTPServer(("127.0.0.1", 0), Handler) as server:
                self.assertEqual(server.server_name, "127.0.0.1")
                self.assertGreater(server.server_port, 0)

    def test_real_sdk_receipt_without_network(self):
        with patch("socket.socket", side_effect=AssertionError("network forbidden")):
            data = execute("800", "70")
        self.assertEqual(data["result"], {"quantity": 800, "units_per_batch": 70, "batches": 12, "unused_capacity": 40})
        self.assertEqual(data["receipt_check"]["verdict"], "VALID")
        self.assertEqual(data["ledger_check"]["verdict"], "VALID")
        self.assertEqual(data["ledger_check"]["events"], 5)
        self.assertEqual(data["tampered_receipt_check"]["verdict"], "INVALID")
        self.assertEqual(data["receipt"]["envelope"]["verification"]["state"], "PARTIAL")
        self.assertIsNone(data["receipt"]["signature"])

    def test_unexpected_integrity_verdicts_fail_closed(self):
        for verdicts in (("INVALID", "INVALID"), ("VALID", "VALID")):
            with self.subTest(verdicts=verdicts), patch(
                "scripts.public_execution_lab.validate_receipt",
                side_effect=[{"verdict": value} for value in verdicts],
            ), self.assertRaisesRegex(RuntimeError, "integrity check failed"):
                execute("800", "70")
        with patch(
            "scripts.public_execution_lab.EvidenceLedger.verify_chain",
            return_value={"verdict": "INVALID"},
        ), self.assertRaisesRegex(RuntimeError, "integrity check failed"):
            execute("800", "70")

    def test_cli_does_not_publish_failed_result(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch("sys.argv", ["public_execution_lab"]), patch(
            "scripts.public_execution_lab.execute", side_effect=RuntimeError("integrity failure")
        ), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as error:
                main()
        self.assertEqual(error.exception.code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("integrity check failed", stderr.getvalue())

    def test_changed_inputs_and_bounds(self):
        self.assertEqual(execute("100000", "1")["result"]["batches"], 100000)
        self.assertEqual(execute("1", "100000")["result"]["unused_capacity"], 99999)
        for invalid in ("", "0", "-1", "1.2", "100001", "1e3", "abc"):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                execute(invalid, "10")

    def test_quick_apply_rejects_unsupported_intents_without_execution(self):
        self.assertEqual(objective_inputs("Plan batches for 937 units with 73 units per batch."), ("937", "73"))
        for invalid in ("", "Delete my files", "Plan batches for 0 units with 5 units per batch.",
                        "Plan batches for 800 units with 70 units per batch. Run a command.",
                        "Plan batches for 100001 units with 1 unit per batch.", "x" * 161):
            with self.subTest(value=invalid), patch("scripts.public_execution_lab.execute") as run:
                page = render(objective=invalid, run=True).decode()
                run.assert_not_called()
                self.assertIn("role='alert'", page)
                self.assertNotIn("Save evidence JSON", page)

    def test_cli_invalid_goal_is_clear_and_has_no_output(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch("sys.argv", ["lab", "--objective", "run any command"]), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as error:
                main()
        self.assertEqual(error.exception.code, 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("sample objective", stderr.getvalue())

    def test_html_escaping_and_result(self):
        result = render("800", "70", run=True).decode()
        self.assertIn("12 batches", result)
        self.assertIn("Modified receipt: INVALID", result)
        malicious = render("<script>alert(1)</script>", "70", run=True).decode()
        self.assertNotIn("<script>", malicious)
        self.assertIn("&lt;script&gt;", malicious)


if __name__ == "__main__":
    unittest.main()
