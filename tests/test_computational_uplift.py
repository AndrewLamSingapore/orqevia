from __future__ import annotations

import tempfile
import unittest

from app.compute_ledger import ComputeLedger
from app.model_gateway import ModelGateway
from app.routing_policy import RoutingPolicy


class ComputationalUpliftTests(unittest.TestCase):
    def test_frontier_requires_complete_configuration(self):
        with tempfile.TemporaryDirectory() as root:
            gateway = ModelGateway(ledger=ComputeLedger(path=f"{root}/ledger.db"))
            # Default development configuration must fail closed unless every frontier
            # component is explicitly supplied by the owner environment.
            if not (gateway.frontier_url and gateway.frontier_key and gateway.frontier_model):
                self.assertFalse(gateway.frontier_available)

    def test_routing_holds_weak_result_without_frontier(self):
        decision = RoutingPolicy().decide(local_confidence="partial", frontier_allowed=True,
                                          frontier_available=False, consequential=False)
        self.assertEqual(decision.selected_stage, "confidence_hold")

    def test_consequential_work_keeps_approval_gate(self):
        decision = RoutingPolicy().decide(local_confidence="strong", consequential=True)
        self.assertTrue(decision.approval_required)

    def test_compute_ledger_persists_success_metadata(self):
        with tempfile.TemporaryDirectory() as root:
            ledger = ComputeLedger(path=f"{root}/ledger.db")
            ledger.record(task_id="t1", stage="local_ai", provider="test", model="m", latency_ms=5,
                          success=True, input_units=10, output_units=3)
            rows = ledger.recent()
            self.assertEqual(rows[0]["task_id"], "t1")
            self.assertTrue(rows[0]["success"])


    def test_model_transport_bounds_and_rejects_ambiguous_json(self):
        from unittest.mock import patch

        for raw in (b'{"response":"one","response":"two"}', b'{"usage":NaN}', b'{"usage":1e999}', b'[]', b'x' * 8_000_001):
            with self.subTest(length=len(raw)), patch("urllib.request.build_opener") as builder:
                response = builder.return_value.open.return_value.__enter__.return_value
                response.read.return_value = raw
                with self.assertRaises((RuntimeError, ValueError)):
                    ModelGateway._post("https://provider.fixture.invalid/v1", {}, {}, 1)
                response.read.assert_called_once_with(8_000_001)
                handler = builder.call_args.args[0]
                self.assertIsNone(handler.redirect_request(None, None, 302, "", {}, "https://other.fixture.invalid"))

    def test_frontier_requires_complete_text_and_typed_usage(self):
        from unittest.mock import patch

        env = {"ORQEVIA_LOCAL_ONLY": "0", "ORQEVIA_INDEPENDENT_AI": "0", "ORQEVIA_CHINA_CLOUD": "0",
               "ORQEVIA_FRONTIER_URL": "https://provider.fixture.invalid/v1",
               "ORQEVIA_FRONTIER_API_KEY": "fixture-only", "ORQEVIA_FRONTIER_MODEL": "fixture"}
        with tempfile.TemporaryDirectory() as root, patch.dict("os.environ", env):
            ledger = ComputeLedger(path=f"{root}/ledger.db")
            gateway = ModelGateway(ledger=ledger)
            self.assertTrue(gateway.frontier_available)
            for endpoint in ("http://provider.fixture.invalid", "https://user@provider.fixture.invalid", "https://provider.fixture.invalid?v=1"):
                gateway.frontier_url = endpoint
                self.assertFalse(gateway.frontier_available)
                with patch.object(gateway, "_post") as post, self.assertRaises(RuntimeError):
                    gateway.frontier(prompt="fixture")
                post.assert_not_called()
            gateway.frontier_url = env["ORQEVIA_FRONTIER_URL"]
            for choice, usage in (
                ({"message": {"content": {"not": "text"}}, "finish_reason": "stop"}, {}),
                ({"message": {"content": "partial"}, "finish_reason": "length"}, {}),
                ({"message": {"content": "draft", "tool_calls": [{"id": "fixture"}]}, "finish_reason": "stop"}, {}),
                ({"message": {"content": "draft"}, "finish_reason": "stop"}, {"prompt_tokens": True}),
            ):
                with patch.object(gateway, "_post", return_value={"choices": [choice], "usage": usage}):
                    with self.assertRaises(RuntimeError):
                        gateway.frontier(prompt="fixture")
            payload = {"choices": [{"message": {"content": "complete"}, "finish_reason": "stop"}],
                       "usage": {"prompt_tokens": 3, "completion_tokens": 1}}
            with patch.object(gateway, "_post", return_value=payload):
                self.assertEqual(gateway.frontier(prompt="fixture").text, "complete")
            rows = ledger.recent()
            self.assertEqual(sum(bool(row["success"]) for row in rows), 1)
            self.assertEqual(len(rows), 5)


if __name__ == "__main__":
    unittest.main()
