"""Local-only deployment policy. Legacy provider code is not enabled in this profile."""

from __future__ import annotations

import json
from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
import os
from urllib.parse import urlsplit


def independent_ai() -> bool:
    """Explicit sovereign-inference candidate; malformed switches fail closed."""
    return (os.getenv("ORQEVIA_INDEPENDENT_AI", "0") != "0"
            or os.getenv("ORQEVIA_CHINA_CLOUD", "0") != "0")


def china_cloud() -> bool:
    """Exact opt-in; explicit offline mode and invalid switches take precedence."""
    return (os.getenv("ORQEVIA_CHINA_CLOUD", "0") == "1"
            and os.getenv("ORQEVIA_INDEPENDENT_AI", "0") in {"0", "1"}
            and os.getenv("ORQEVIA_LOCAL_ONLY", "0") == "0")


def local_only() -> bool:
    return (os.getenv("ORQEVIA_LOCAL_ONLY", "0") != "0"
            or (independent_ai() and not china_cloud()))


_CHINA_ADMISSION = ContextVar("china_cloud_admission", default=None)


def china_entry_allowed(entry: dict) -> bool:
    """Admit only explicitly qualified, pinned mainland text routes."""
    from .openai_deepseek_providers import DeepSeekChatProvider
    from .qwen_china_provider import QwenChinaChatProvider
    from .kimi_china_provider import KimiChinaChatProvider
    from .glm_china_provider import GLMChinaChatProvider
    adapters={"deepseek_chat":DeepSeekChatProvider,"qwen_china_chat":QwenChinaChatProvider,"kimi_china_chat":KimiChinaChatProvider,"glm_china_chat":GLMChinaChatProvider}
    adapter=adapters.get(entry.get("provider_kind"))
    return (adapter is not None
            and entry.get("enabled") is True
            and entry.get("qualification_status") == "QUALIFIED"
            and entry.get("location") == "cloud"
            and entry.get("endpoint") == adapter.ENDPOINT
            and entry.get("secret_ref") == adapter.SECRET_REF
            and entry.get("capabilities") == ["text_generation"]
            and isinstance(entry.get("model"), str) and bool(entry["model"])
            and not entry.get("fallback_ids"))


def china_job_allowed(entry: dict, job: dict) -> bool:
    try:
        reserved = Decimal(str(job.get("estimated_cost_usd", 0)))
        ceiling = Decimal(str(job.get("max_cost_usd", 0)))
        return (china_entry_allowed(entry) and job.get("allow_cloud") in (True, 1)
                and job.get("data_classification") == "CLOUD_PERMITTED"
                and job.get("preferred_provider") == entry.get("id")
                and reserved.is_finite() and ceiling.is_finite()
                and 0 < reserved <= ceiling)
    except (InvalidOperation, TypeError, ValueError):
        return False


@contextmanager
def china_admission(entry: dict, job: dict):
    """Scope a governed queue dispatch; direct adapters cannot self-admit."""
    from .provider_runtime import ProviderFailure
    if china_cloud() and not china_job_allowed(entry, job):
        raise ProviderFailure("CHINA_CLOUD_ADMISSION_DENIED", pre_execution=True)
    token = _CHINA_ADMISSION.set((entry.get("endpoint"), entry.get("secret_ref"), entry.get("model")) if china_cloud() else None)
    try:
        yield
    finally:
        _CHINA_ADMISSION.reset(token)


def cloud_stream_allowed(endpoint, secret_ref, model) -> bool:
    if local_only():
        return False
    if not china_cloud():
        return True
    return _CHINA_ADMISSION.get() == (endpoint, secret_ref, getattr(model, "name", None))


def validate_approved_models(models: tuple[str, ...]) -> None:
    """Require explicit reviewed local names; names are not provenance proof."""
    try:
        approved = json.loads(os.getenv("ORQEVIA_INDEPENDENT_MODEL_ALLOWLIST", "[]"))
    except (ValueError, TypeError):
        raise ValueError("Independent AI requires a JSON array of approved local model names") from None
    if not isinstance(approved, list) or not approved or any(not isinstance(x, str) or not x or x != x.strip() or "cloud" in x.lower() for x in approved):
        raise ValueError("Independent AI requires explicit approved local model names")
    if not models or any(model not in approved for model in models):
        raise ValueError("Independent AI rejects unapproved configured models")


def validate_local_runtime(url: str, models: tuple[str, ...]) -> None:
    """Restrict the supported isolated profile to loopback or its Compose service."""
    parsed = urlsplit(url)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "::1", "localhost", "ollama"}
        or parsed.port != 11434
        or parsed.username
        or parsed.password
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Local-only inference requires the isolated Ollama service")
    if any(not model or "cloud" in model.lower() for model in models):
        raise ValueError("Local-only inference excludes cloud model references")
    if independent_ai():
        validate_approved_models(models)


def private_knowledge_base() -> str:
    """Only the existing host bridge or isolated Compose knowledge service."""
    value = os.getenv("ORQEVIA_LOCAL_INTELLIGENCE_URL", "http://host.docker.internal:8150")
    if value not in ("http://host.docker.internal:8150", "http://knowledge:8150"):
        raise ValueError("Local intelligence target unavailable")
    return value
