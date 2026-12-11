import math
import struct
import unittest
from unittest.mock import patch

from scripts.neural_communication_lab import decode, encode, run, scale, train


class NeuralCommunicationLabTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.params = train()
        cls.result = run()

    def test_split_and_baselines(self):
        r = self.result
        self.assertEqual(r["train_cases"], 768)
        self.assertEqual(r["holdout_cases"], 256)
        self.assertEqual(len(set(r["holdout_capacities"])), 8)
        self.assertEqual(r["metrics"]["text"]["correct"], 256)
        self.assertEqual(r["metrics"]["json"]["correct"], 256)

    def test_content_sensitive_transfer(self):
        m = self.result["metrics"]
        self.assertGreaterEqual(m["latent"]["correct"], 244)
        for control in ("no_message", "counterfactual", "zero", "random"):
            self.assertGreater(m["latent"]["correct"] - m[control]["correct"], 25)
        self.assertNotEqual(encode(1, self.params), encode(32, self.params))

    def test_payload_cost_is_not_assumed_better(self):
        m = self.result["metrics"]
        self.assertEqual(m["latent"]["bytes"], 8 * 256)
        self.assertGreater(m["latent"]["bytes"], m["text"]["bytes"])

    def test_scope_and_no_network(self):
        for key in ("execution_authorized", "external_model_invoked", "production_qualified"):
            self.assertIs(self.result[key], False)
        with patch("socket.socket", side_effect=AssertionError("network forbidden")):
            result = run()
        self.assertEqual(result["model_sha256"], self.result["model_sha256"])
        for k, v in result["metrics"].items():
            self.assertEqual(v["correct"], self.result["metrics"][k]["correct"])
            self.assertEqual(v["bytes"], self.result["metrics"][k]["bytes"])

    def test_reject_invalid_wire(self):
        for payload in (
            b"",
            b"123456789",
            bytearray(8),
            struct.pack("<2f", math.nan, 0),
            struct.pack("<2f", math.inf, 0),
            struct.pack("<2f", 1.01, 0),
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                decode(payload, 16, self.params)
        for x in (0, 33, True, 1.0, "1"):
            with self.subTest(x=x), self.assertRaises(ValueError):
                scale(x)


if __name__ == "__main__":
    unittest.main()
