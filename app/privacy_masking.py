"""Deterministic masking for report export: emails, phones and tokens."""
from __future__ import annotations

import re

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE = re.compile(r"(?<!\d)(\+?\d[\d\s().-]{6,}\d)(?!\d)")
_BEARER = re.compile(r"(?i)\b(bearer\s+)([A-Za-z0-9._~+/=-]+)")
# Preserve the existing source-only exposure scan contract. These are recognized
# patterns, never a guarantee that arbitrary strings contain no secrets.
PATTERNS = {
    'github_token': re.compile(r'\bgh[pousr]_[A-Za-z0-9]{30,255}\b'),
    'aws_access_key_id': re.compile(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'),
    'private_key_header': re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    'assigned_secret': re.compile(r'(?im)\b(?:password|api_key|access_token|secret)\s*[:=]\s*[\"\x27]?[^\s\"\x27]{12,256}'),
}
_PRIVATE_KEY = re.compile(
    r"-----BEGIN (?:[A-Z0-9]+ )?PRIVATE KEY-----.*?(?:-----END (?:[A-Z0-9]+ )?PRIVATE KEY-----|\Z)",
    re.S,
)
_ASSIGNED = re.compile(
    r"""(?i)(\b(?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|password|passwd|secret|authorization|credential)["']?\s*[:=]\s*)(?:"(?:\\[^\r\n]|[^"\\\r\n])*(?:"|(?=[\r\n]|\Z))|'(?:\\[^\r\n]|[^'\\\r\n])*(?:'|(?=[\r\n]|\Z))|[^\s,;]+)"""
)
# Credentials may use camelCase or snake_case. Suffix matching deliberately
# preserves ordinary numeric measurement fields such as input_tokens.
_CREDENTIAL_FIELD = re.compile(
    r"(?i)(?:passwords?|passwd|secrets?|token|(?:access|refresh|session|auth|bearer)[_-]?tokens|api[_-]?keys?|authorization|private[_-]?keys?|cookies?|credentials?)(?:[_-]?hash)?$"
)

def credential_field(name: str) -> bool:
    return bool(_CREDENTIAL_FIELD.search(name))

def redact_secret_text(text: str) -> str:
    """Fully redact recognized secret values; no partial token prefixes."""
    text = _PRIVATE_KEY.sub("[REDACTED PRIVATE KEY]", text)
    text = _BEARER.sub(r"\1[REDACTED]", text)
    text = _ASSIGNED.sub(r"\1[REDACTED]", text)
    for pattern in PATTERNS.values():
        text = pattern.sub("[REDACTED]", text)
    return text



def mask_email(value: str) -> str:
    user, _, domain = value.rpartition("@")
    masked = user[:1] + "***" + user[-1:] if len(user) > 2 else "***"
    return masked + "@" + domain


def mask_phone(value: str) -> str:
    digits = "".join(ch for ch in value if ch.isdigit())
    return "***-***-" + digits[-4:] if len(digits) >= 4 else "***"


def mask_token(value: str) -> str:
    return value[:4] + "***" if len(value) > 8 else "***"


def mask_text(text: str) -> str:
    """Mask emails, phone numbers and bearer tokens in free text."""
    masked = redact_secret_text(text)
    masked = _EMAIL.sub(lambda m: mask_email(m.group(0)), masked)
    return _PHONE.sub(lambda m: mask_phone(m.group(0)), masked)
