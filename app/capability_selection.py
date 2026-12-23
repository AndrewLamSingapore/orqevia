"""Select one owned reasoning capability without a reporting hierarchy."""

from __future__ import annotations

import json
from pathlib import Path
import re
import unicodedata

from .agent_registry import RegistryError, load_agent_registry

ROUTES_PATH = Path(__file__).resolve().parents[1] / "config/task_capability_routes.json"


def select_capability(objective: str) -> str:
    routes = json.loads(ROUTES_PATH.read_text(encoding="utf-8"))
    if routes.get("schema") != "orqevia.task-capability-routes.v1":
        raise RegistryError("unsupported task capability routes")
    available = {
        capability
        for agent in load_agent_registry()["agents"]
        if agent.get("lifecycle_status") == "active"
        for capability in agent["capability_requirements"]
    }
    fallback = routes.get("default")
    if fallback not in available:
        raise RegistryError("default reasoning capability is unavailable")
    normalized = unicodedata.normalize("NFKC", objective).casefold()
    # Both normalized tokens and validated English terms contain only ASCII
    # letters/digits and single spaces; padding preserves whole-token matching.
    text = " " + " ".join(re.findall(r"[a-z0-9]+", normalized)) + " "
    han_segments = re.findall(r"[\u3400-\u4dbf\u4e00-\u9fff]+", normalized)
    best, best_score = fallback, 0
    seen = set()
    for route in routes["routes"]:
        capability, terms = route["capability"], route["terms"]
        if capability in seen or not isinstance(terms, list) or not terms:
            raise RegistryError("invalid task capability route")
        seen.add(capability)
        if any(not isinstance(term, str) or not re.fullmatch(r"[a-z0-9]+(?: [a-z0-9]+)*", term) for term in terms):
            raise RegistryError("invalid task capability term")
        zh_terms = route.get("zh_terms", [])
        if not isinstance(zh_terms, list) or any(
            not isinstance(term, str) or not re.fullmatch(r"[\u3400-\u4dbf\u4e00-\u9fff]+", term)
            for term in zh_terms
        ):
            raise RegistryError("invalid Chinese task capability term")
        if capability not in available:
            continue
        score = sum(f" {term} " in text for term in set(terms))
        score += sum(any(term in segment for segment in han_segments) for term in set(zh_terms))
        if score > best_score:
            best, best_score = capability, score
    return best
