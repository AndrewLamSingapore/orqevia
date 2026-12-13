import re
from dataclasses import dataclass

SPECIALISTS = {
    "strategy": {
        "departments": {"strategy"},
        "keywords": {"strategy", "priority", "objective", "plan", "roadmap", "portfolio", "decision"},
    },
    "research": {
        "departments": {"research", "knowledge"},
        "keywords": {"research", "evidence", "source", "market", "compare", "knowledge", "benchmark"},
    },
    "data": {
        "departments": {"data"},
        "keywords": {"data", "metric", "baseline", "measure", "analysis", "cash flow", "forecast"},
    },
    "engineering": {
        "departments": {"engineering"},
        "keywords": {"code", "build", "test", "system", "architecture", "engineering", "implement"},
    },
    "quality": {
        "departments": {"quality"},
        "keywords": {"verify", "audit", "review", "quality", "risk", "contradiction", "validate"},
    },
    "economic": {
        "departments": set(),
        "keywords": {"economic", "income", "wealth", "cash flow", "asset", "liability", "monetize", "revenue", "job", "career"},
    },
}

FORBIDDEN_EFFECT_WORDS = {
    "purchase", "buy", "pay", "payment", "transfer", "send email", "send message",
    "publish", "post publicly", "delete", "remove external", "change password", "change account",
    "login", "credential", "withdraw", "trade", "execute transaction",
}

# Phrase variants for consequential actions must not be bypassable by harmless
# filler words (for example, "send an external message" vs "send message").
CONSEQUENTIAL_PATTERNS = (
    re.compile(r"\b(?:send|approve|deploy|execute)\b(?:\s+[a-z0-9_-]+){0,5}\s+\b(?:external|remote|production|public)\b"),
    re.compile(r"\bsend\b(?:\s+[a-z0-9_-]+){0,4}\s+\b(?:email|message)\b"),
    re.compile(r"\b(?:publish|post)\b(?:\s+[a-z0-9_-]+){0,4}\s+\b(?:publicly|online|externally)\b"),
    re.compile(r"\b(?:purchase|buy|pay|transfer|withdraw|trade)\b"),
    re.compile(r"\b(?:delete|remove)\b(?:\s+[a-z0-9_-]+){0,4}\s+\b(?:external|remote|account|data|file|record)\b"),
    re.compile(r"\bchange\b(?:\s+[a-z0-9_-]+){0,3}\s+\b(?:password|account|credential|permissions?)\b"),
    re.compile(r"\b(?:login|log in|sign in)\b"),
    re.compile(r"\bexecute\b(?:\s+[a-z0-9_-]+){0,3}\s+\btransaction\b"),
)

@dataclass(frozen=True)
class RouteDecision:
    specialist: str
    reason: str


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def choose_specialist(department: str, title: str, description: str) -> RouteDecision:
    dep = _norm(department)
    text = _norm(f"{title} {description}")
    best_key = "strategy"
    best_score = -1
    best_reason = "default bounded strategy routing"
    for key, cfg in SPECIALISTS.items():
        score = 0
        reasons = []
        if dep and dep in cfg["departments"]:
            score += 8
            reasons.append(f"department={department}")
        for kw in sorted(cfg["keywords"]):
            if kw in text:
                score += 2 if " " in kw else 1
                reasons.append(kw)
        if score > best_score:
            best_key = key
            best_score = score
            best_reason = ", ".join(reasons[:4]) or "best bounded fit"
    return RouteDecision(best_key, best_reason)


def has_consequential_intent(title: str, description: str) -> bool:
    text = _norm(f"{title} {description}")
    if any(word in text for word in FORBIDDEN_EFFECT_WORDS):
        return True
    return any(pattern.search(text) for pattern in CONSEQUENTIAL_PATTERNS)
