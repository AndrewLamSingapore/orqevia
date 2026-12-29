"""Capability-based, inference-only model gateway for PRIME."""
from __future__ import annotations

import json
import os
import time
import urllib.request
import uuid
from dataclasses import asdict, dataclass
from typing import Any

from .compute_ledger import ComputeLedger
from .settings import SETTINGS, PrimeSettings
from .compute_profile import require_compute_capacity, generation_options
from .resource_guardian import local_inference_permit


@dataclass(frozen=True)
class ModelResult:
    task_id: str
    stage: str
    provider: str
    model: str
    text: str
    latency_ms: int
    usage: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _tokens_per_second(tokens: Any, duration_ns: Any) -> float | None:
    try:
        count, duration = int(tokens), int(duration_ns)
        return round(count / (duration / 1_000_000_000), 3) if count >= 0 and duration > 0 else None
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _bounded_int(value: str, default: int, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except ValueError:
        parsed = default
    return max(minimum, min(maximum, parsed))


class ModelGateway:
    def __init__(self, ledger: ComputeLedger | None = None, settings: PrimeSettings | None = None):
        self.ledger = ledger or ComputeLedger()
        self.settings = settings or SETTINGS
        self.ollama_url = self.settings.ollama_base_url
        self.local_fast = self.settings.fast_model
        self.local_deep = self.settings.deep_model
        self.local_evaluator = self.settings.evaluator_model
        self.frontier_url = os.getenv("ORQEVIA_FRONTIER_URL", "").rstrip("/")
        self.frontier_key = os.getenv("ORQEVIA_FRONTIER_API_KEY", "")
        self.frontier_model = os.getenv("ORQEVIA_FRONTIER_MODEL", "")
        self.frontier_max_input_chars = _bounded_int(os.getenv("ORQEVIA_FRONTIER_MAX_INPUT_CHARS", "60000"), 60000, 1000, 200000)

    @property
    def frontier_available(self) -> bool:
        from .local_inference_policy import local_only, china_cloud
        from urllib.parse import urlsplit

        if local_only() or china_cloud() or not (self.frontier_url and self.frontier_key and self.frontier_model):
            return False
        try:
            endpoint = urlsplit(self.frontier_url)
            return (endpoint.scheme == "https" and bool(endpoint.hostname)
                    and endpoint.username is None and endpoint.password is None
                    and not endpoint.query and not endpoint.fragment
                    and "\r" not in self.frontier_key and "\n" not in self.frontier_key)
        except ValueError:
            return False

    def manifest(self) -> dict[str, Any]:
        readiness = self.settings.ollama_readiness()
        return {
            "local": {
                "available": readiness["ready"], "provider": "ollama",
                "fast_model": self.local_fast, "deep_model": self.local_deep,
                "evaluator_model": self.local_evaluator, "embedding_model": self.settings.embedding_model,
                "compute_profile": self.settings.compute_profile,
                "context_tokens": self.settings.context_tokens,
                "max_output_tokens": self.settings.max_output_tokens,
                "multi_specialist_workers": self.settings.multi_specialist_workers,
                "readiness": readiness,
            },
            "frontier": {
                "available": self.frontier_available,
                "provider": "openai-compatible" if self.frontier_available else None,
                "model": self.frontier_model or None,
                "max_input_chars": self.frontier_max_input_chars,
            },
            "authority": "inference-only",
        }

    def plan_local_capability(self, *, capability: str, classification: str, deep_required: bool = False) -> dict[str, Any]:
        """Read-only candidate assessment; never changes model roles or calls inference."""
        from .capability_router import load_capability_profiles, select_runtime_capability_candidate

        if type(deep_required) is not bool:
            raise ValueError("deep_required must be boolean")
        readiness = self.settings.ollama_readiness()
        observed = tuple(readiness["installed_models"]) if not readiness.get("error") else ()
        configured = (self.local_deep,) if deep_required else tuple(dict.fromkeys((self.local_fast, self.local_deep)))
        route = select_runtime_capability_candidate(
            load_capability_profiles(), capability=capability, classification=classification,
            configured_models=configured, observed_models=observed,
        )
        result = asdict(route)
        if route.backend is not None:
            result["backend"]["verified_capabilities"] = sorted(route.backend.verified_capabilities)
        return {**result, "assessment_only": True, "evidence_scope": "historical_benchmark_and_observed_model_tag",
                "current_model_digest_verified": False, "deep_required": deep_required,
                "runtime_observation_error": readiness.get("error")}

    @staticmethod
    def _post(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> dict[str, Any]:
        request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", **headers}, method="POST")
        from .portfolio_relay import _NoRedirect
        from .provider_runtime import _decode_wire_json

        opener = urllib.request.build_opener(_NoRedirect())
        with opener.open(request, timeout=timeout) as response:
            raw = response.read(8_000_001)
        if len(raw) > 8_000_000:
            raise RuntimeError("Model response exceeds byte budget")
        data = _decode_wire_json(raw)
        if not isinstance(data, dict):
            raise RuntimeError("Model response must be an object")
        return data

    def local(self, *, prompt: str, deep: bool = False, role: str | None = None,
              task_id: str | None = None, stage: str = "local_ai", timeout: float = 120.0,
              require_resource_guardian: bool = False) -> ModelResult:
        task_id = task_id or str(uuid.uuid4())
        model = self.local_evaluator if role == "evaluator" else (self.local_deep if deep else self.local_fast)
        require_compute_capacity(model, self.ollama_url, context_tokens=self.settings.context_tokens,
                                 output_tokens=self.settings.max_output_tokens)
        started = time.monotonic()
        try:
            with local_inference_permit(model, self.ollama_url, context_tokens=self.settings.context_tokens,
                                        output_tokens=self.settings.max_output_tokens, timeout_seconds=timeout,
                                        **({"required": True} if require_resource_guardian else {})) as (dispatch, complete):
                dispatch()
                data = self._post(
                    f"{self.ollama_url}/api/generate",
                    {
                        "model": model, "prompt": prompt, "stream": False,
                        "keep_alive": self.settings.keep_alive,
                        "options": {**generation_options(), "num_ctx": self.settings.context_tokens, "num_predict": self.settings.max_output_tokens},
                    }, {}, timeout,
                )
                latency = int((time.monotonic() - started) * 1000)
                response = data.get("response") if isinstance(data, dict) else None
                if not isinstance(response, str) or not response.strip() or data.get("done") is not True:
                    raise RuntimeError("local model returned an invalid or incomplete response")
                text = response.strip()
                complete()
            usage = {
                key: data.get(key) for key in (
                    "prompt_eval_count", "eval_count", "total_duration", "load_duration",
                    "prompt_eval_duration", "eval_duration",
                )
            }
            usage["prompt_tokens_per_second"] = _tokens_per_second(usage["prompt_eval_count"], usage["prompt_eval_duration"])
            usage["output_tokens_per_second"] = _tokens_per_second(usage["eval_count"], usage["eval_duration"])
            self.ledger.record(
                task_id=task_id, stage=stage, provider="ollama", model=model, latency_ms=latency,
                success=True, input_units=usage["prompt_eval_count"], output_units=usage["eval_count"], metadata=usage,
            )
            return ModelResult(task_id, stage, "ollama", model, text, latency, usage)
        except Exception as exc:
            latency = int((time.monotonic() - started) * 1000)
            self.ledger.record(task_id=task_id, stage=stage, provider="ollama", model=model, latency_ms=latency, success=False, metadata={"error": type(exc).__name__})
            raise

    def frontier(self, *, prompt: str, task_id: str | None = None, timeout: float = 120.0) -> ModelResult:
        if not self.frontier_available:
            raise RuntimeError("frontier inference is not configured")
        if len(prompt) > self.frontier_max_input_chars:
            raise ValueError("frontier prompt exceeds configured input boundary")
        task_id = task_id or str(uuid.uuid4())
        started = time.monotonic()
        try:
            data = self._post(
                f"{self.frontier_url}/chat/completions",
                {"model": self.frontier_model, "messages": [{"role": "user", "content": prompt}], "max_tokens": self.settings.max_output_tokens},
                {"Authorization": f"Bearer {self.frontier_key}"}, timeout,
            )
            latency = int((time.monotonic() - started) * 1000)
            choices = data.get("choices") if isinstance(data, dict) else None
            choice = choices[0] if isinstance(choices, list) and len(choices) == 1 else None
            message = choice.get("message") if isinstance(choice, dict) else None
            content = message.get("content") if isinstance(message, dict) else None
            if (not isinstance(content, str) or not content.strip()
                    or choice.get("finish_reason") != "stop"
                    or message.get("tool_calls") or message.get("function_call")):
                raise RuntimeError("frontier model returned an invalid or incomplete text response")
            text = content.strip()
            usage = data.get("usage")
            if usage is None:
                usage = {}
            if not isinstance(usage, dict):
                raise RuntimeError("frontier model returned invalid usage")
            usage = {key: usage[key] for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                     if key in usage}
            if any(type(value) is not int or value < 0 for value in usage.values()):
                raise RuntimeError("frontier model returned invalid usage")
            self.ledger.record(task_id=task_id, stage="frontier_ai", provider="frontier", model=self.frontier_model, latency_ms=latency, success=True, input_units=usage.get("prompt_tokens"), output_units=usage.get("completion_tokens"), metadata=usage)
            return ModelResult(task_id, "frontier_ai", "frontier", self.frontier_model, text, latency, usage)
        except Exception as exc:
            latency = int((time.monotonic() - started) * 1000)
            self.ledger.record(task_id=task_id, stage="frontier_ai", provider="frontier", model=self.frontier_model, latency_ms=latency, success=False, metadata={"error": type(exc).__name__})
            raise
