import json
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.cn001_maxwell_reference import DEMO_POLICY, execute, parse_request

REQUEST = {
    "operation": "unstuff",
    "container_size": "40ft",
    "cartons": 800,
    "skus": 20,
    "crew_size": 4,
    "special_handling": True,
}


def raw(data):
    return json.dumps(data).encode("utf-8")


class CN001Tests(unittest.TestCase):
    def test_actual_estimator_and_evidence(self):
        with patch("socket.socket", side_effect=AssertionError("network forbidden")):
            output = execute(raw(REQUEST))
        self.assertEqual(output["result"]["estimated_worker_hours"], "17.750")
        self.assertEqual(output["result"]["planned_hours_per_worker"], "4.5")
        self.assertEqual(output["result"]["billable_worker_hours"], "18.0")
        self.assertEqual(output["checks"]["receipt"]["verdict"], "VALID")
        self.assertEqual(output["checks"]["ledger"]["verdict"], "VALID")
        self.assertEqual(output["checks"]["tampered"]["verdict"], "INVALID")
        self.assertEqual(output["receipt"]["envelope"]["verification"]["state"], "PARTIAL")
        self.assertIsNone(output["receipt"]["signature"])
        self.assertNotIn("sgd", json.dumps(output).lower())

    def test_policy_parity(self):
        import maxwell_toolkit.estimator as estimator

        policy = Path(estimator.__file__).resolve().parents[1] / "config" / "demo_policy.json"
        self.assertEqual(json.loads(policy.read_text(encoding="utf-8")), DEMO_POLICY)

    def test_negative_requests(self):
        invalid = [
            raw({**REQUEST, "url": "https://invalid.example"}),
            raw({**REQUEST, "tenant_id": "owner"}),
            raw({**REQUEST, "operation": "shell"}),
            raw({**REQUEST, "operation": []}),
            raw({**REQUEST, "cartons": True}),
            raw({**REQUEST, "cartons": 1.5}),
            raw({**REQUEST, "cartons": 0}),
            raw({**REQUEST, "cartons": 100001}),
            raw({**REQUEST, "crew_size": 65}),
            raw({**REQUEST, "skus": 801}),
            raw({**REQUEST, "special_handling": "true"}),
            raw({k: v for k, v in REQUEST.items() if k != "operation"}),
            b'{"cartons":1,"cartons":2}',
            b"{" * 2049,
            b"null",
            b"\xff",
        ]
        for value in invalid:
            with self.subTest(value=value[:80]), self.assertRaises(ValueError):
                parse_request(value)

    def test_disposable_receipts(self):
        first, second = execute(raw(REQUEST)), execute(raw(REQUEST))
        self.assertNotEqual(first["receipt"]["envelope"]["action_id"], second["receipt"]["envelope"]["action_id"])
        self.assertEqual(first["result"], second["result"])


if __name__ == "__main__":
    unittest.main()
