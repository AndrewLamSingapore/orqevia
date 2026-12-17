"""Shared credential and bounded scope checks; no runtime or open-access authority."""

import hashlib
import hmac
import math
import time


def bearer_matches(authorization, policy):
    supplied = authorization[7:] if authorization and authorization.startswith("Bearer ") else ""
    digest = hashlib.sha256(supplied.encode()).hexdigest()
    return bool(supplied) and hmac.compare_digest(digest, str(policy.get("token_sha256", "")))


def scope_is_current(policy, capability):
    try:
        expiry = float(policy["expires_at"])
        scopes = policy.get("capabilities", [])
        return math.isfinite(expiry) and expiry > time.time() and isinstance(scopes, list) and capability in scopes
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
