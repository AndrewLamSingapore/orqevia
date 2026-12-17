"""ORQEVIA runtime configuration loader."""
from __future__ import annotations

import os
import re
import urllib.request
from dataclasses import asdict, dataclass
from typing import Any


def _env(name: str, default: str) -> str:
    value = os.getenv(name, default).strip()
    return value or default


def _int_env(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(_env(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, min(maximum, value))


def _keep_alive_env(name: str, default: str) -> str | int:
    value = _env(name, default)
    try:
        numeric = int(value)
    except ValueError:
        return value
    return numeric


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validated_model_inventory(payload: Any) -> list[dict[str, Any]]:
    """Normalize exact model identities; never interpret a malformed inventory as empty."""
    if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
        raise ValueError("invalid model inventory")
    rows = []
    names = set()
    for model in payload["models"]:
        if not isinstance(model, dict):
            raise ValueError("invalid model row")
        name = model.get("name") or model.get("model")
        if not isinstance(name, str) or not name or name != name.strip() or name in names:
            raise ValueError("invalid or duplicate model name")
        if "name" in model and "model" in model and model["name"] != model["model"]:
            raise ValueError("ambiguous model identity")
        names.add(name)
        rows.append({"name": name, "digest": model.get("digest"), "size": model.get("size")})
    return rows


def read_ollama_object(endpoint: str, path: str, *, timeout: float, limit: int = 1048576) -> dict:
    """Bounded, credential-free local runtime observation; never follow redirects."""
    from .provider_runtime import _decode_wire_json

    if path not in {"/api/version", "/api/tags", "/api/ps"}:
        raise ValueError("Unsupported model observation path")
    request = urllib.request.Request(endpoint.rstrip("/") + path, headers={"Accept": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    with opener.open(request, timeout=timeout) as response:
        if response.status != 200:
            raise ValueError("Model observation unavailable")
        raw = response.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Model observation exceeds limit")
    payload = _decode_wire_json(raw)
    if not isinstance(payload, dict):
        raise ValueError("Invalid model observation")
    return payload


def read_runtime_identity(endpoint: str, *, timeout: float, limit: int, lowercase_digest: bool = False, expected_version: str | None = None):
    """Read and validate runtime version and exact installed model identities."""
    version = read_ollama_object(endpoint, "/api/version", timeout=timeout, limit=limit).get("version")
    if not isinstance(version, str) or not version or version != version.strip():
        raise ValueError("Invalid runtime version")
    # Reject a mismatched runtime before requesting its inventory.
    if expected_version is not None and version != expected_version:
        return version, {}
    payload = read_ollama_object(endpoint, "/api/tags", timeout=timeout, limit=limit)
    models = validated_model_inventory(payload)
    if any("name" not in row for row in payload["models"]):
        raise ValueError("Missing exact installed model name")
    pattern = r"[0-9a-f]{64}" if lowercase_digest else r"[0-9a-fA-F]{64}"
    installed = {}
    for model in models:
        digest = model["digest"]
        if not isinstance(digest, str) or re.fullmatch(pattern, digest) is None:
            raise ValueError("Invalid installed model digest")
        installed[model["name"]] = digest
    return version, installed


@dataclass(frozen=True)
class PrimeSettings:
    ollama_base_url: str
    fast_model: str
    deep_model: str
    embedding_model: str
    multi_specialist_workers: int
    evaluator_model: str = ""
    compute_profile: str = "compat"
    context_tokens: int = 8192
    max_output_tokens: int = 2048
    keep_alive: str | int = "2m"

    def __post_init__(self) -> None:
        if not self.evaluator_model:
            object.__setattr__(self, "evaluator_model", self.deep_model)
        from .local_inference_policy import independent_ai, local_only, validate_local_runtime
        if local_only() or independent_ai():
            validate_local_runtime(self.ollama_base_url, self.required_models)

    @classmethod
    def from_env(cls) -> "PrimeSettings":
        fast = _env("ORQEVIA_FAST_MODEL", "gemma3:1b")
        deep = _env("ORQEVIA_DEEP_MODEL", "gemma3:4b")
        profile = _env("ORQEVIA_COMPUTE_PROFILE", "balanced").lower()
        if profile not in {"compat", "balanced", "max"}:
            profile = "balanced"
        worker_default = {"compat": 2, "balanced": 3, "max": 4}[profile]
        context_default = {"compat": 8192, "balanced": 16384, "max": 32768}[profile]
        output_default = {"compat": 2048, "balanced": 4096, "max": 8192}[profile]
        return cls(
            ollama_base_url=_env("OLLAMA_BASE_URL", "http://ollama:11434").rstrip("/"),
            fast_model=fast,
            deep_model=deep,
            evaluator_model=_env("ORQEVIA_EVALUATOR_MODEL", deep),
            embedding_model=_env("ORQEVIA_EMBED_MODEL", "embeddinggemma:300m-qat-q4_0"),
            compute_profile=profile,
            multi_specialist_workers=_int_env("ORQEVIA_MULTI_SPECIALIST_WORKERS", worker_default, 1, 6),
            context_tokens=_int_env("ORQEVIA_CONTEXT_TOKENS", context_default, 2048, 131072),
            max_output_tokens=_int_env("ORQEVIA_MAX_OUTPUT_TOKENS", output_default, 256, 32768),
            keep_alive=_keep_alive_env("ORQEVIA_MODEL_KEEP_ALIVE", "2m"),
        )

    @property
    def required_models(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys((self.fast_model, self.deep_model, self.evaluator_model, self.embedding_model)))

    def as_public_dict(self) -> dict[str, Any]:
        return {**asdict(self), "required_models": list(self.required_models)}

    def ollama_readiness(self, timeout: float = 5.0) -> dict[str, Any]:
        try:
            payload = read_ollama_object(self.ollama_base_url, "/api/tags", timeout=timeout)
            installed = sorted(model["name"] for model in validated_model_inventory(payload))
            missing = [model for model in self.required_models if model not in installed]
            return {"ready": not missing, "installed_models": installed, "required_models": list(self.required_models), "missing_models": missing, "error": None}
        except Exception as exc:
            return {"ready": False, "installed_models": [], "required_models": list(self.required_models), "missing_models": list(self.required_models), "error": type(exc).__name__}


SETTINGS = PrimeSettings.from_env()
