import unittest
from unittest.mock import patch

from app.local_inference_policy import independent_ai, local_only, validate_local_runtime, china_cloud, china_entry_allowed, china_job_allowed, china_admission, cloud_stream_allowed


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


class ChinaCloudProfileTests(unittest.TestCase):
    def test_explicit_modes_and_offline_precedence(self):
        with patch.dict("os.environ", {"ORQEVIA_INDEPENDENT_AI": "1", "ORQEVIA_CHINA_CLOUD": "1", "ORQEVIA_LOCAL_ONLY": "0"}):
            self.assertTrue(independent_ai())
            self.assertTrue(china_cloud())
            self.assertFalse(local_only())
        with patch.dict("os.environ", {"ORQEVIA_CHINA_CLOUD": "1", "ORQEVIA_LOCAL_ONLY": "1"}):
            self.assertFalse(china_cloud())
            self.assertTrue(local_only())
        with patch.dict("os.environ", {"ORQEVIA_CHINA_CLOUD": "invalid", "ORQEVIA_LOCAL_ONLY": "0"}):
            self.assertFalse(china_cloud())
            self.assertTrue(local_only())

    def test_qualified_direct_route_and_explicit_budget(self):
        from types import SimpleNamespace
        entry = {"id": "direct-cn", "enabled": True, "qualification_status": "QUALIFIED", "location": "cloud", "provider_kind": "deepseek_chat", "endpoint": "https://api.deepseek.com/chat/completions", "secret_ref": "env:DEEPSEEK_API_KEY", "capabilities": ["text_generation"], "model": "fixture-model"}
        job = {"allow_cloud": True, "data_classification": "CLOUD_PERMITTED", "preferred_provider": "direct-cn", "estimated_cost_usd": 0.01, "max_cost_usd": 0.02}
        self.assertTrue(china_entry_allowed(entry))
        self.assertTrue(china_job_allowed(entry, job))
        for override in ({"provider_kind":"huggingface"}, {"endpoint":"https://api.openai.com/v1/responses"}, {"qualification_status":"UNQUALIFIED"}, {"fallback_ids":["foreign"]}):
            self.assertFalse(china_entry_allowed({**entry, **override}))
        for override in ({"allow_cloud":False}, {"data_classification":"SENSITIVE"}, {"preferred_provider":None}, {"max_cost_usd":0}, {"estimated_cost_usd":float("nan")}):
            self.assertFalse(china_job_allowed(entry, {**job, **override}))
        with patch.dict("os.environ", {"ORQEVIA_INDEPENDENT_AI":"1", "ORQEVIA_CHINA_CLOUD":"1", "ORQEVIA_LOCAL_ONLY":"0"}):
            model = SimpleNamespace(name="fixture-model")
            self.assertFalse(cloud_stream_allowed(entry["endpoint"],entry["secret_ref"],model))
            with china_admission(entry,job):
                self.assertTrue(cloud_stream_allowed(entry["endpoint"],entry["secret_ref"],model))
                self.assertFalse(cloud_stream_allowed("https://api.openai.com/v1/responses","env:OPENAI_API_KEY",model))
                self.assertFalse(cloud_stream_allowed(entry["endpoint"],entry["secret_ref"],SimpleNamespace(name="other")))
            self.assertFalse(cloud_stream_allowed(entry["endpoint"],entry["secret_ref"],model))


    def test_mandatory_cost_check_even_without_optional_budget_config(self):
        from decimal import Decimal
        from types import SimpleNamespace
        from app.reasoning_budgets import ReasoningBudget, verify_reserved_cost
        from app.provider_runtime import ProviderFailure
        model = SimpleNamespace(context_tokens=2000, input_usd_million=Decimal("10"), cached_usd_million=None, output_usd_million=Decimal("20"))
        budget = ReasoningBudget(model, 100, 10, False)
        messages = [{"role": "user", "content": "中文测试"}]
        with self.assertRaisesRegex(ProviderFailure, "REASONING_BUDGET_COST_EXCEEDED"):
            verify_reserved_cost(budget, {"estimated_cost_usd": "0.0001", "max_cost_usd": "0.0001"}, messages, mandatory=True)
        verify_reserved_cost(budget, {"estimated_cost_usd": "0.01", "max_cost_usd": "0.01"}, messages, mandatory=True)

class ChinaActivationTemplateTests(unittest.TestCase):
    def test_four_exact_bindings_remain_unqualified_and_disabled(self):
        import json
        from pathlib import Path
        from app.openai_deepseek_providers import DeepSeekChatProvider
        from app.qwen_china_provider import QwenChinaChatProvider
        from app.kimi_china_provider import KimiChinaChatProvider
        from app.glm_china_provider import GLMChinaChatProvider
        template = json.loads((Path(__file__).resolve().parents[1] / "config/provider-gateway.activation-template.json").read_text(encoding="utf-8"))
        self.assertEqual(template["status"], "PREPARATION_ONLY_NOT_ACTIVATED")
        self.assertEqual(template["models"], [])
        routes = {"deepseek_chat": DeepSeekChatProvider, "qwen_china_chat": QwenChinaChatProvider,
                  "kimi_china_chat": KimiChinaChatProvider, "glm_china_chat": GLMChinaChatProvider}
        for kind, adapter in routes.items():
            with self.subTest(kind=kind):
                entry = template["activation_templates"][kind]
                self.assertEqual(entry["provider_kind"], kind)
                self.assertEqual(entry["endpoint"], adapter.ENDPOINT)
                self.assertEqual(entry["secret_ref"], adapter.SECRET_REF)
                self.assertIs(entry["enabled"], False)
                self.assertEqual(entry["qualification_status"], "UNVERIFIED")
                self.assertEqual(entry["capabilities"], ["text_generation"])
                for field in ("model", "context_tokens", "output_tokens", "input_usd_million", "output_usd_million", "cached_usd_million", "rate_evidence", "capability_evidence"):
                    self.assertIsNone(entry[field], field)
                self.assertFalse(china_entry_allowed({**entry, "location": "cloud"}))


class DeepSeekBoundedTextRequestTests(unittest.TestCase):
    def test_explicit_non_thinking_and_exact_output_cap(self):
        from types import SimpleNamespace
        from app.openai_deepseek_providers import DeepSeekChatProvider
        def forbidden_secret(_):
            raise AssertionError('request construction must not resolve credentials')
        adapter = DeepSeekChatProvider(secret_resolver=forbidden_secret)
        messages = [{'role': 'user', 'content': '中文 synthetic test'}]
        for limit in (1, 16, 128):
            with self.subTest(limit=limit):
                self.assertEqual(adapter.request_body(SimpleNamespace(name='deepseek-flash'), messages, limit), {
                    'model': 'deepseek-flash', 'messages': messages, 'stream': True,
                    'thinking': {'type': 'disabled'},
                    'stream_options': {'include_usage': True}, 'max_tokens': limit,
                })


def test_private_knowledge_target_is_exact_and_fail_closed(monkeypatch):
    import pytest
    from app.local_inference_policy import private_knowledge_base

    monkeypatch.delenv("ORQEVIA_LOCAL_INTELLIGENCE_URL", raising=False)
    assert private_knowledge_base() == "http://host.docker.internal:8150"
    for target in ("http://host.docker.internal:8150", "http://knowledge:8150"):
        monkeypatch.setenv("ORQEVIA_LOCAL_INTELLIGENCE_URL", target)
        assert private_knowledge_base() == target
    for target in ("", "https://knowledge:8150", "http://knowledge:8151",
                   "http://knowledge:8150/", "http://knowledge:8150?x=1",
                   "http://knowledge:8150#x", "http://knowledge:8150@evil.invalid",
                   "http://knowledge.evil.invalid:8150", " http://knowledge:8150"):
        monkeypatch.setenv("ORQEVIA_LOCAL_INTELLIGENCE_URL", target)
        with pytest.raises(ValueError, match="target unavailable"):
            private_knowledge_base()
