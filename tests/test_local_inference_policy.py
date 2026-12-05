import unittest
from unittest.mock import patch

from app.local_inference_policy import independent_ai, local_only, validate_local_runtime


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


class IndependentAIProfileTests(unittest.IsolatedAsyncioTestCase):
    def test_independence_overrides_legacy_cloud_flag(self):
        with patch.dict("os.environ", {"ORQEVIA_INDEPENDENT_AI": "1", "ORQEVIA_LOCAL_ONLY": "0"}):
            self.assertTrue(independent_ai())
            self.assertTrue(local_only())
        with patch.dict("os.environ", {"ORQEVIA_INDEPENDENT_AI": "invalid", "ORQEVIA_LOCAL_ONLY": "0"}):
            self.assertTrue(local_only())

    def test_explicit_local_models_required(self):
        env = {"ORQEVIA_INDEPENDENT_AI": "1", "ORQEVIA_INDEPENDENT_MODEL_ALLOWLIST": '["qwen3:4b","qwen3-embedding:0.6b"]'}
        with patch.dict("os.environ", env):
            validate_local_runtime("http://ollama:11434", ("qwen3:4b", "qwen3-embedding:0.6b"))
            for models in (("gemma3:4b",), ("qwen3:4b", "gemma3:1b"), (), ("qwen3:cloud",)):
                with self.subTest(models=models), self.assertRaises(ValueError):
                    validate_local_runtime("http://ollama:11434", models)
        for invalid in ("[]", "null", "{}", "invalid", '[""]', '[1]'):
            with patch.dict("os.environ", {"ORQEVIA_INDEPENDENT_AI": "1", "ORQEVIA_INDEPENDENT_MODEL_ALLOWLIST": invalid}):
                with self.assertRaises(ValueError):
                    validate_local_runtime("http://ollama:11434", ("qwen3:4b",))

    async def test_direct_cloud_adapter_blocked_before_secret_lookup(self):
        from app.provider_runtime import ChatCompletionProvider, ProviderFailure
        from app.openai_deepseek_providers import OpenAIResponsesProvider, DeepSeekChatProvider
        def no_secret(_):
            raise AssertionError("credential lookup forbidden")
        adapters = (ChatCompletionProvider("https://example.invalid/api", "fixture", secret_resolver=no_secret),
                    OpenAIResponsesProvider(secret_resolver=no_secret),
                    DeepSeekChatProvider(secret_resolver=no_secret))
        with patch.dict("os.environ", {"ORQEVIA_INDEPENDENT_AI": "1", "ORQEVIA_LOCAL_ONLY": "0"}):
            for adapter in adapters:
                with self.subTest(adapter=type(adapter).__name__), self.assertRaisesRegex(ProviderFailure, "LOCAL_ONLY_POLICY"):
                    await anext(adapter.stream(None, [], 1))
