"""Local-only deployment policy. Legacy provider code is not enabled in this profile."""

from __future__ import annotations

import json
import os
from urllib.parse import urlsplit


def independent_ai() -> bool:
    """Explicit sovereign-inference candidate; malformed switches fail closed."""
    return os.getenv("ORQEVIA_INDEPENDENT_AI", "0") != "0"


def local_only() -> bool:
    # Independent mode cannot be overridden by ORQEVIA_LOCAL_ONLY=0.
    return independent_ai() or os.getenv("ORQEVIA_LOCAL_ONLY", "0") != "0"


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
