"""Deterministic model selection. A route is never execution authority."""
from dataclasses import dataclass
from enum import IntEnum
import re


class Tier(IntEnum):
    NANO = 0
    MINI = 1
    FLAGSHIP = 2


@dataclass(frozen=True)
class Backend:
    name: str
    model: str
    tier: Tier
    location: str
    available: bool = True


@dataclass(frozen=True)
class Route:
    state: str
    reason: str
    backend: Backend | None = None
    grants_execution_authority: bool = False


CLASSIFICATIONS = frozenset({'LOCAL_ONLY','CLOUD_PERMITTED','SENSITIVE','RESTRICTED'})
SECRET = re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:api[_-]?key|password|secret|access[_-]?token)\s*[:=]\s*\S+|\bBearer\s+\S+', re.I)


def classify_for_cloud(classification: str, text: str) -> bool:
    """Explicit metadata is necessary but insufficient for external disclosure."""
    return type(classification) is str and classification == 'CLOUD_PERMITTED' and type(text) is str and not SECRET.search(text)


def required_tier(objective: str, context: str = '') -> Tier:
    """Conservative deterministic triage; availability never lowers requirement."""
    text=objective.lower()
    if len(context)>16000 or any(term in text for term in ('formal proof','threat model','cryptographic protocol','novel research')):
        return Tier.FLAGSHIP
    if len(context)>4000 or any(term in text for term in ('multi-file','refactor','concurrency','architecture','debug')):
        return Tier.MINI
    return Tier.NANO


def _valid_backend_identifier(value):
    return type(value) is str and bool(value) and value == value.strip() and value.isprintable()


def _lowest_backend(backends, minimum_tier, location):
    """Stable lowest sufficient tier without sorting or materializing candidates."""
    return min((b for b in backends if isinstance(b, Backend)
                and type(b.location) is str and b.location == location
                and b.available is True and isinstance(b.tier, Tier) and b.tier >= minimum_tier
                and _valid_backend_identifier(b.name) and _valid_backend_identifier(b.model)),
               key=lambda b: (b.tier, b.name), default=None)


def _select_backend(backends, minimum_tier, classification, text, local_saturated,
                    cloud_authorized, reasons):
    """Shared selection mechanics; callers retain their authorization contract."""
    local = _lowest_backend(backends, minimum_tier, 'local')
    if local is not None and not local_saturated:
        return Route('READY', reasons[0], local)
    if cloud_authorized and classify_for_cloud(classification, text):
        cloud = _lowest_backend(backends, minimum_tier, 'cloud')
        if cloud is not None:
            return Route('READY', reasons[1], cloud)
    if local is not None:
        return Route('QUEUED', reasons[2], local)
    return Route('UNAVAILABLE', reasons[3])


def select_route(backends: tuple[Backend,...], *, minimum_tier: Tier,
                 classification: str, text: str, local_saturated: bool = False,
                 provider_authorized: bool = False, disclosure_authorized: bool = False,
                 cost_authorized: bool = False) -> Route:
    if type(classification) is not str or classification not in CLASSIFICATIONS:
        return Route('DENIED','Unknown data classification')
    if type(text) is not str or any(type(flag) is not bool for flag in (
        local_saturated, provider_authorized, disclosure_authorized, cost_authorized
    )):
        return Route('DENIED','Invalid routing metadata')
    if not isinstance(minimum_tier,Tier):
        return Route('DENIED','Unknown model tier')
    return _select_backend(
        backends, minimum_tier, classification, text, local_saturated,
        provider_authorized and disclosure_authorized and cost_authorized,
        ('Lowest sufficient available local tier',
         'Governed cloud candidate; independent TAP lease still required',
         'Local capacity is occupied; preserve measured slot limit',
         'No authorized available backend satisfies the required tier'),
    )


def select_direct_route(backends: tuple[Backend,...], *, minimum_tier: Tier,
                        classification: str,text: str,local_saturated: bool=False) -> Route:
    """Select available compute; data residency/secret handling are not action approvals."""
    if (type(classification) is not str or classification not in CLASSIFICATIONS
            or not isinstance(minimum_tier,Tier) or type(text) is not str
            or type(local_saturated) is not bool):
        return Route('UNAVAILABLE','Invalid routing metadata')
    return _select_backend(
        backends, minimum_tier, classification, text, local_saturated, True,
        ('Lowest sufficient local tier',
         'Available cloud tier within data-residency constraints',
         'Local slots occupied',
         'No available backend satisfies tier and data residency'),
    )
