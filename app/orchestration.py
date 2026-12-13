import re
from dataclasses import dataclass

SPECIALISTS = {
    "strategy": {
        "name": "Strategy Specialist",
        "purpose": "Turns objectives into bounded internal strategy, priorities and decision-ready plans.",
        "departments": {"strategy"},
        "keywords": {"strategy", "priority", "objective", "plan", "roadmap", "portfolio", "decision"},
    },
    "research": {
        "name": "Research Specialist",
        "purpose": "Synthesizes supplied evidence and frames research gaps without inventing external evidence.",
        "departments": {"research", "knowledge"},
        "keywords": {"research", "evidence", "source", "market", "compare", "knowledge", "benchmark"},
    },
    "data": {
        "name": "Data Specialist",
        "purpose": "Analyzes only real local datasets explicitly available to ORQEVIA; never invents rows, databases, measurements, users, percentages, locations or behavioral observations.",
        "departments": {"data"},
        "keywords": {"data", "metric", "baseline", "measure", "analysis", "cash flow", "forecast"},
    },
    "engineering": {
        "name": "Engineering Specialist",
        "purpose": "Designs, validates and improves internal technical artifacts within ORQEVIA's existing safety boundary.",
        "departments": {"engineering"},
        "keywords": {"code", "build", "test", "system", "architecture", "engineering", "implement"},
    },
    "quality": {
        "name": "Quality Specialist",
        "purpose": "Critiques, verifies and audits internal outputs for completeness, consistency and unsupported claims.",
        "departments": {"quality"},
        "keywords": {"verify", "audit", "review", "quality", "risk", "contradiction", "validate"},
    },
    "economic": {
        "name": "Economic Specialist",
        "purpose": "Connects objectives to income, cash flow, assets, liabilities, career capital and long-term wealth.",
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
        for kw in cfg["keywords"]:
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
