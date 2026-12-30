"""Evidence-backed model routing. Selection never grants execution authority."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path


PROFILE_PATH = Path(__file__).resolve().parent.parent / "config" / "model_capabilities.v1.json"
PRIVATE_CLASSES = frozenset({"LOCAL_ONLY", "SENSITIVE", "RESTRICTED"})


@dataclass(frozen=True)
class CapabilityBackend:
    name: str
    model: str
    location: str
    median_latency_seconds: float
    verified_capabilities: frozenset[str]
    available: bool = True


@dataclass(frozen=True)
class CapabilityRoute:
    state: str
    capability: str
    reason: str
    backend: CapabilityBackend | None = None
    grants_execution_authority: bool = False


def _valid_latency(value: object) -> bool:
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value) and value > 0
    except OverflowError:
        return False


def _valid_identifier(value: object) -> bool:
    return type(value) is str and bool(value) and value == value.strip() and value.isprintable()


def _valid_capability(value: object) -> bool:
    return _valid_identifier(value) and value == value.lower()


def _capabilities(value: object) -> frozenset[str]:
    if type(value) is not list or not all(_valid_capability(item) for item in value):
        raise ValueError("invalid capability evidence")
    labels = frozenset(value)
    if len(labels) != len(value):
        raise ValueError("duplicate capability evidence")
    return labels


def _unambiguous_backends(backends):
    """Reject duplicate evidence identities just as the file loader does.

    Keep an unrelated qualified fallback; never let ordering, availability or
    a faster conflicting row erase another observation of the same identity.
    This is candidate selection only, not model or execution authorization.
    """
    by_identity = {}
    for backend in backends:
        if (isinstance(backend, CapabilityBackend)
                and _valid_identifier(backend.name)
                and _valid_identifier(backend.model)):
            identity = (backend.name, backend.model)
            if identity in by_identity:
                by_identity[identity] = None
            else:
                by_identity[identity] = backend
    return (backend for backend in by_identity.values() if backend is not None)


def load_capability_profiles(path: Path = PROFILE_PATH) -> tuple[CapabilityBackend, ...]:
    from .deterministic_ops import parse_strict_json

    with path.open("r", encoding="utf-8") as stream:
        data = parse_strict_json(stream.read(2_000_001))
    if (not isinstance(data, dict) or data.get("schema_version") != "1.0"
            or data.get("privacy") != "LOCAL_ONLY"):
        raise ValueError("unsupported or unsafe capability profile")
    rows = data.get("profiles")
    if type(rows) is not list or not rows:
        raise ValueError("at least one measured capability profile is required")
    profiles = []
    seen = set()
    for raw in rows:
        if not isinstance(raw, dict) or raw.get("location") != "local":
            raise ValueError("v1 measured profiles must be local objects")
        name, model = raw.get("name"), raw.get("model")
        capabilities = _capabilities(raw.get("verified_capabilities"))
        failed = _capabilities(raw.get("failed_capabilities", []))
        if (not _valid_identifier(name) or not _valid_identifier(model) or not capabilities
                or capabilities & failed or (name, model) in seen):
            raise ValueError("invalid capability profile")
        available = raw.get("available", True)
        if type(available) is not bool:
            raise ValueError("capability profile availability must be boolean")
        latency = raw.get("median_latency_seconds")
        if not _valid_latency(latency):
            raise ValueError("capability profile requires finite measured positive latency")
        seen.add((name, model))
        profiles.append(CapabilityBackend(name, model, "local", float(latency), capabilities, available))
    return tuple(profiles)


def select_capability_route(
    backends: tuple[CapabilityBackend, ...],
    *,
    capability: str,
    classification: str,
    local_saturated: bool = False,
) -> CapabilityRoute:
    wanted = capability.strip().lower() if type(capability) is str else ""
    if not _valid_capability(wanted):
        return CapabilityRoute("DENIED", wanted, "Valid capability is required")
    if type(classification) is not str or classification not in {"LOCAL_ONLY", "CLOUD_PERMITTED", "SENSITIVE", "RESTRICTED"}:
        return CapabilityRoute("DENIED", wanted, "Unknown data classification")
    if type(local_saturated) is not bool:
        return CapabilityRoute("DENIED", wanted, "Invalid local capacity observation")
    local = min(
        (
            backend
            for backend in _unambiguous_backends(backends)
            if type(backend.location) is str
            and backend.location == "local"
            and backend.available is True
            and _valid_identifier(backend.name)
            and _valid_identifier(backend.model)
            and type(backend.verified_capabilities) is frozenset
            and wanted in backend.verified_capabilities
            and all(_valid_capability(item) for item in backend.verified_capabilities)
            and _valid_latency(backend.median_latency_seconds)
        ),
        key=lambda backend: (backend.median_latency_seconds, backend.name),
        default=None,
    )
    if local is not None and not local_saturated:
        return CapabilityRoute("READY", wanted, "Fastest locally measured backend that passed this capability", local)
    if local is not None:
        return CapabilityRoute("QUEUED", wanted, "Verified local capability exists but governed local capacity is occupied", local)
    if wanted == "structured_output":
        return CapabilityRoute("VERIFY_REQUIRED", wanted, "No model passed strict JSON; use deterministic schema enforcement and verify before acceptance")
    privacy = " for private data" if classification in PRIVATE_CLASSES else ""
    return CapabilityRoute("UNAVAILABLE", wanted, f"No available benchmark-verified backend satisfies this capability{privacy}")


def select_runtime_capability_candidate(
    backends: tuple[CapabilityBackend, ...],
    *,
    capability: str,
    classification: str,
    configured_models: tuple[str, ...],
    observed_models: tuple[str, ...],
    local_saturated: bool = False,
) -> CapabilityRoute:
    """Intersect historical benchmark evidence with runtime role and observed tag availability.

    A READY candidate is not proof of current model digest, general competence,
    or execution authority. The caller must preserve its existing release gates.
    """
    if (
        type(local_saturated) is not bool
        or type(configured_models) is not tuple
        or type(observed_models) is not tuple
        or any(not _valid_identifier(model) for model in configured_models + observed_models)
    ):
        return CapabilityRoute("DENIED", capability if type(capability) is str else "", "Invalid runtime eligibility metadata")
    present_models = set(configured_models).intersection(observed_models)
    eligible = tuple(
        backend for backend in backends
        if isinstance(backend, CapabilityBackend)
        and _valid_identifier(backend.model)
        and backend.model in present_models
    )
    return select_capability_route(
        eligible, capability=capability, classification=classification, local_saturated=local_saturated
    )
