"""Offline cloud target and reboot evidence checks; never authorizes actions."""

import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
from pathlib import Path
from uuid import UUID


def require(condition, code):
    if not condition:
        raise ValueError(code)


def uuid_valid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value and UUID(value).int != 0
    except (ValueError, TypeError, AttributeError):
        return False


def target_check(approved, observed):
    """Compare private operator-approved scope with read-only CLI metadata."""
    require(isinstance(approved, dict) and isinstance(observed, dict), "invalid_metadata")
    require(
        set(approved) == {"cloud", "account", "region", "scope", "monthly_limit_minor", "currency"},
        "invalid_approval_fields",
    )
    cloud = approved["cloud"]
    require(cloud in ("azure-global", "azure-china", "aws-global", "aws-china", "alibaba-overseas", "alibaba-mainland"), "unsupported_cloud")
    require(approved["scope"] == "isolated-qualification", "scope_denied")
    limit = approved["monthly_limit_minor"]
    require(type(limit) is int and 0 < limit <= 1000000, "invalid_budget")
    require(approved["currency"] in ("CNY", "SGD", "USD"), "invalid_currency")
    region = approved["region"]
    require(isinstance(region, str) and re.fullmatch(r"[a-z0-9-]{2,40}", region), "invalid_region")
    require(observed.get("region") == region, "region_mismatch")
    identity = observed.get("identity")
    require(isinstance(identity, dict), "missing_identity")
    account = approved["account"]
    if cloud.startswith("azure"):
        expected = "AzureChinaCloud" if cloud == "azure-china" else "AzureCloud"
        require(identity.get("environmentName") == expected, "cloud_mismatch")
        require(uuid_valid(account) and identity.get("id") == account, "account_mismatch")
        require(identity.get("state") == "Enabled", "subscription_disabled")
        require(region.startswith("china") == (cloud == "azure-china"), "partition_region_mismatch")
    elif cloud.startswith("alibaba-"):
        # Deliberately limited to the three candidate regions, not all ECS regions.
        candidates = {"alibaba-overseas": ("cn-hongkong", "ap-southeast-1"),
                      "alibaba-mainland": ("cn-wuhan-lr",)}
        require(region in candidates[cloud], "partition_region_mismatch")
        require(
            isinstance(account, str) and re.fullmatch(r"[0-9]{16}", account)
            and identity.get("AccountId") == account,
            "account_mismatch",
        )
        arn = identity.get("Arn")
        require(isinstance(arn, str), "invalid_principal")
        # Accept scoped RAM users and documented STS assumed roles, never root.
        prefix = re.escape(account)
        require(
            re.fullmatch(r"acs:ram::" + prefix + r":user/[^/\s:]+", arn)
            or re.fullmatch(r"acs:sts::" + prefix + r":assumed-role/[^/\s:]+/[^/\s:]+", arn),
            "cloud_mismatch",
        )
        principal = identity.get("PrincipalId")
        require(isinstance(principal, str) and bool(principal.strip()), "invalid_principal")
    else:
        partition = "aws-cn" if cloud == "aws-china" else "aws"
        require(
            isinstance(account, str) and re.fullmatch(r"[0-9]{12}", account) and identity.get("Account") == account,
            "account_mismatch",
        )
        arn = identity.get("Arn")
        require(isinstance(arn, str), "invalid_principal")
        parts = arn.split(":", 5)
        require(
            len(parts) == 6
            and parts[:2] == ["arn", partition]
            and parts[2] in ("iam", "sts")
            and parts[3] == ""
            and parts[4] == account
            and (
                (parts[2] == "iam" and re.fullmatch(r"user/(?:[A-Za-z0-9_+=,.@-]+/)*[A-Za-z0-9_+=,.@-]+", parts[5]))
                or (parts[2] == "sts" and re.fullmatch(r"assumed-role/[A-Za-z0-9_+=,.@-]+/[A-Za-z0-9_+=,.@-]+", parts[5]))
            ),
            "cloud_mismatch",
        )
        require(
            (region in ("cn-north-1", "cn-northwest-1"))
            if cloud == "aws-china"
            else not region.startswith("cn-") and not region.startswith("us-gov-") and not region.startswith("us-iso"),
            "partition_region_mismatch",
        )
    return {
        "status": "PASS",
        "cloud": cloud,
        "scope": "metadata-match-only",
        "budget_enforced": False,
        "deployment_authorized": False,
    }


def reboot_check(before, after):
    """Validate comparison of two operator-collected observations, not attestation."""
    for record in (before, after):
        require(
            isinstance(record, dict)
            and set(record) == {"host_id_sha256", "invocation_id", "boot_id", "revision",
                                "receipt_sha256", "replay", "service_active", "uid"},
            "invalid_receipt",
        )
        require(uuid_valid(record["boot_id"]), "invalid_boot_id")
        for field, length in (("revision", 40), ("receipt_sha256", 64),
                              ("host_id_sha256", 64), ("invocation_id", 32)):
            value = record[field]
            require(isinstance(value, str) and re.fullmatch(r"[0-9a-f]{%d}" % length, value)
                    and any(char != "0" for char in value), "invalid_digest")
        require(type(record["uid"]) is int and record["uid"] > 0, "nonroot_required")
        require(record["service_active"] is True and type(record["replay"]) is bool, "service_not_active")
    require(before["host_id_sha256"] == after["host_id_sha256"], "host_changed")
    require(before["invocation_id"] != after["invocation_id"], "same_invocation")
    require(before["boot_id"] != after["boot_id"], "same_boot")
    require(before["revision"] == after["revision"], "revision_changed")
    require(before["receipt_sha256"] == after["receipt_sha256"], "receipt_changed")
    require(before["uid"] == after["uid"], "identity_changed")
    require(before["replay"] is False and after["replay"] is True, "replay_not_proven")
    return {
        "status": "PASS",
        "scope": "observation-comparison-only",
        "boot_changed": True,
        "reported_host_equal": True,
        "invocation_changed": True,
        "receipt_equal": True,
        "independent_attestation": False,
    }


_REVIEW_DOMAIN = "orqevia.cloud-reboot-review.ed25519.v1"


def review_signed_bytes(review):
    """Domain-separated exact review claim; no key selection from evidence."""
    payload = {"domain": _REVIEW_DOMAIN,
               "review": {key: value for key, value in review.items() if key != "signature"}}
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"),
                     ensure_ascii=False, allow_nan=False).encode("utf-8")
    require(len(raw) <= 65536, "review_too_large")
    return raw


def _utc(value):
    require(isinstance(value, str), "invalid_review_time")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(stamp.utcoffset() is not None, "invalid_review_time")
    return stamp.astimezone(timezone.utc)


def _hex(value, length):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{%d}" % length, value) is not None and value != "0" * length


def verify_reboot_review(review, policy, *, now):
    """Authenticate an independent reviewer claim, not provider or host attestation.

    Policy must come from a separate protected operator channel. A fresh
    challenge is required for each trial; challenge reuse prevention is the
    operator's responsibility. This check never grants deployment authority.
    """
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    require(isinstance(policy, dict) and set(policy) == {
        "public_key_hex", "public_key_sha256", "challenge", "target_sha256",
        "revision", "host_id_sha256", "issued_at", "expires_at"
    }, "invalid_review_policy")
    require(isinstance(review, dict) and set(review) == {
        "challenge", "target_sha256", "reviewed_at", "before", "after", "signature"
    }, "invalid_review")
    for field, length in (("public_key_hex", 64), ("public_key_sha256", 64),
                          ("challenge", 64), ("target_sha256", 64),
                          ("revision", 40), ("host_id_sha256", 64)):
        require(_hex(policy[field], length), "invalid_review_policy")
    require(_hex(review["signature"], 128), "invalid_signature")
    key = bytes.fromhex(policy["public_key_hex"])
    require(hmac.compare_digest(hashlib.sha256(key).hexdigest(), policy["public_key_sha256"]),
            "public_key_pin_mismatch")
    require(review["challenge"] == policy["challenge"]
            and review["target_sha256"] == policy["target_sha256"], "review_scope_mismatch")
    require(isinstance(now, datetime) and now.utcoffset() is not None, "invalid_review_clock")
    issued, reviewed, expires = (_utc(policy["issued_at"]), _utc(review["reviewed_at"]),
                                 _utc(policy["expires_at"]))
    require(issued <= reviewed <= now < expires and 0 < (expires - issued).total_seconds() <= 86400,
            "review_time_unqualified")
    comparison = reboot_check(review["before"], review["after"])
    require(review["before"]["revision"] == policy["revision"]
            and review["before"]["host_id_sha256"] == policy["host_id_sha256"], "review_subject_mismatch")
    try:
        Ed25519PublicKey.from_public_bytes(key).verify(
            bytes.fromhex(review["signature"]), review_signed_bytes(review))
    except InvalidSignature:
        raise ValueError("review_signature_invalid") from None
    return {**comparison, "scope": "authenticated-review-claim-only",
            "review_signature_verified": True, "independent_attestation": False,
            "deployment_authorized": False}


def load(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate_metadata")
            result[key] = value
        return result

    with Path(path).open("rb") as stream:
        raw = stream.read(65537)
    require(len(raw) <= 65536, "metadata_too_large")
    return json.loads(raw, object_pairs_hook=unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=("target", "reboot", "review"))
    parser.add_argument("first")
    parser.add_argument("second")
    args = parser.parse_args()
    try:
        first, second = load(args.first), load(args.second)
        if args.check == "review":
            result = verify_reboot_review(first, second, now=datetime.now(timezone.utc))
        else:
            result = (target_check if args.check == "target" else reboot_check)(first, second)
    except (ValueError, TypeError, OSError, RecursionError, OverflowError, ImportError):
        # Never echo supplied account identifiers, paths, credentials or data.
        print(json.dumps({"status": "FAIL", "reason": "metadata_invalid_or_mismatch"}))
        return 1
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
