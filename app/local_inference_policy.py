"""Local-only deployment policy. Legacy provider code is not enabled in this profile."""

from __future__ import annotations

import os
from urllib.parse import urlsplit


def local_only() -> bool:
    # Explicit migration profile; legacy installations are not silently changed.
    return os.getenv("ORQEVIA_LOCAL_ONLY", "0") != "0"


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
