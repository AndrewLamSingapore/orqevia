import unittest
from unittest.mock import patch

from app.local_inference_policy import local_only, validate_local_runtime


class LocalInferencePolicyTests(unittest.TestCase):
    def test_explicit_profile_and_invalid_flag_fail_closed(self):
        with patch.dict("os.environ", {"ORQEVIA_LOCAL_ONLY": "1"}):
            self.assertTrue(local_only())
        with patch.dict("os.environ", {"ORQEVIA_LOCAL_ONLY": "invalid"}):
            self.assertTrue(local_only())
        with patch.dict("os.environ", {"ORQEVIA_LOCAL_ONLY": "0"}):
            self.assertFalse(local_only())

    def test_local_endpoint_and_model_constraints(self):
        for url in ("http://ollama:11434", "http://127.0.0.1:11434"):
            validate_local_runtime(url, ("qwen3:4b",))
        for url in (
            "https://example.com:11434",
            "http://example.com:11434",
            "http://localhost:8080",
            "http://ollama:11434/api",
            "http://user@ollama:11434",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_local_runtime(url, ("qwen3:4b",))
        with self.assertRaises(ValueError):
            validate_local_runtime("http://ollama:11434", ("example:cloud",))

    def test_frontier_unavailable_with_ambient_credentials(self):
        from app.model_gateway import ModelGateway

        with patch.dict("os.environ", {"ORQEVIA_LOCAL_ONLY": "1"}):
            gateway = ModelGateway.__new__(ModelGateway)
            gateway.frontier_url = "https://example.invalid"
            gateway.frontier_key = "fixture"
            gateway.frontier_model = "fixture"
            self.assertFalse(gateway.frontier_available)
            with patch.object(gateway, "_post") as post:
                with self.assertRaises(RuntimeError):
                    gateway.frontier(prompt="synthetic")
                post.assert_not_called()
