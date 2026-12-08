"""Nonbillable qualification of pinned China provider admission boundaries."""

import json
import unittest
from decimal import Decimal
from unittest.mock import patch

import httpx

from app.glm_china_provider import GLMChinaChatProvider
from app.kimi_china_provider import KimiChinaChatProvider
from app.local_inference_policy import china_admission, china_entry_allowed, china_job_allowed
from app.openai_deepseek_providers import DeepSeekChatProvider
from app.provider_runtime import ModelSpec, ProviderFailure
from app.qwen_china_provider import QwenChinaChatProvider

ROUTES = (
    ("deepseek_chat", DeepSeekChatProvider, "max_tokens"),
    ("qwen_china_chat", QwenChinaChatProvider, "max_tokens"),
    ("kimi_china_chat", KimiChinaChatProvider, "max_completion_tokens"),
    ("glm_china_chat", GLMChinaChatProvider, "max_tokens"),
)
MODEL = ModelSpec("synthetic-model", "fixture", "MINI", 8192, 128)
CHINA = {"ORQEVIA_CHINA_CLOUD": "1", "ORQEVIA_LOCAL_ONLY": "0", "ORQEVIA_INDEPENDENT_AI": "1"}


def entry_for(kind, adapter):
    return {
        "id": kind,
        "provider_kind": kind,
        "endpoint": adapter.ENDPOINT,
        "secret_ref": adapter.SECRET_REF,
        "location": "cloud",
        "enabled": True,
        "qualification_status": "QUALIFIED",
        "model": MODEL.name,
        "capabilities": ["text_generation"],
    }


def job_for(entry):
    return {
        "allow_cloud": True,
        "data_classification": "CLOUD_PERMITTED",
        "preferred_provider": entry["id"],
        "estimated_cost_usd": Decimal("0.01"),
        "max_cost_usd": Decimal("0.02"),
    }


class ChinaProviderBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def test_pinned_route_and_bounded_request_shape(self):
        for kind, cls, cap in ROUTES:
            with self.subTest(kind=kind):
                adapter = cls()
                entry = entry_for(kind, cls)
                self.assertTrue(china_entry_allowed(entry))
                self.assertTrue(china_job_allowed(entry, job_for(entry)))
                with self.assertRaises(ValueError):
                    cls(secret_ref="env:UNRELATED_FIXTURE_KEY")
                body = adapter.request_body(MODEL, [{"role": "user", "content": "synthetic"}], 7)
                self.assertEqual(body[cap], 7)
                self.assertEqual(body["model"], MODEL.name)
                self.assertIs(body["stream"], True)
                self.assertNotIn("tools", body)
                self.assertNotIn("store", body)

    def test_each_route_denies_unqualified_disclosure_and_budget(self):
        for kind, cls, _ in ROUTES:
            entry = entry_for(kind, cls)
            job = job_for(entry)
            with self.subTest(kind=kind):
                for change in (
                    {"qualification_status": "UNVERIFIED"},
                    {"enabled": False},
                    {"endpoint": "https://untrusted.invalid"},
                    {"secret_ref": "env:UNRELATED_FIXTURE_KEY"},
                    {"fallback_ids": ["other-route"]},
                    {"capabilities": ["tools"]},
                ):
                    self.assertFalse(china_entry_allowed({**entry, **change}))
                for change in (
                    {"allow_cloud": False},
                    {"data_classification": "SENSITIVE"},
                    {"preferred_provider": "other-route"},
                    {"estimated_cost_usd": Decimal("0.03")},
                    {"max_cost_usd": 0},
                    {"estimated_cost_usd": Decimal("NaN")},
                ):
                    self.assertFalse(china_job_allowed(entry, {**job, **change}))

    async def test_offline_and_unadmitted_deny_before_secret_or_transport(self):
        def forbidden(_):
            self.fail("Denied route attempted secret lookup or transport")

        for kind, cls, _ in ROUTES:
            adapter = cls(secret_resolver=forbidden, transport=httpx.MockTransport(forbidden))
            with self.subTest(kind=kind):
                for env, code in (
                    ({**CHINA, "ORQEVIA_LOCAL_ONLY": "1"}, "LOCAL_ONLY_POLICY"),
                    (CHINA, "CHINA_CLOUD_ADMISSION_DENIED"),
                ):
                    with patch.dict("os.environ", env, clear=True):
                        with self.assertRaisesRegex(ProviderFailure, code):
                            await anext(adapter.stream(MODEL, [], 1))

    async def test_scope_reset_and_mock_only_transport(self):
        for kind, cls, cap in ROUTES:
            calls = []
            lookups = []

            def resolve(ref):
                lookups.append(ref)
                return "synthetic-only-credential"

            def handler(request):
                calls.append(request)
                return httpx.Response(401, text="synthetic-only-credential")

            adapter = cls(secret_resolver=resolve, transport=httpx.MockTransport(handler))
            entry = entry_for(kind, cls)
            with self.subTest(kind=kind), patch.dict("os.environ", CHINA, clear=True):
                with china_admission(entry, job_for(entry)):
                    with self.assertRaisesRegex(ProviderFailure, "AUTHENTICATION") as failure:
                        await anext(adapter.stream(MODEL, [], 7))
                    self.assertNotIn("synthetic-only-credential", str(failure.exception))
                with self.assertRaisesRegex(ProviderFailure, "CHINA_CLOUD_ADMISSION_DENIED"):
                    await anext(adapter.stream(MODEL, [], 7))
                self.assertEqual(lookups, [cls.SECRET_REF])
                self.assertEqual(len(calls), 1)
                self.assertEqual(str(calls[0].url), cls.ENDPOINT)
                self.assertEqual(json.loads(calls[0].content)[cap], 7)


if __name__ == "__main__":
    unittest.main()
