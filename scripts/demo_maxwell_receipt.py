"""Fixed synthetic Maxwell workload adapter. No ORQEVIA runtime or customer access."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

MAXWELL_REV = "9c60b839cabdd2a704a27c5a850a8a4755affe43"
DOMAIN = "orqevia.maxwell.synthetic-receipt.v1"


def canonical(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Usage: python -B script.py MAXWELL_CHECKOUT OUTPUT_DIR")
    root = Path(sys.argv[1]).resolve(strict=True)
    out = Path(sys.argv[2]).resolve()
    if git(root, "rev-parse", "HEAD") != MAXWELL_REV or git(root, "status", "--porcelain"):
        raise SystemExit("Require clean, pinned Maxwell checkout")
    # Fixed scope: only the reviewed educational estimator and its public demo policy.
    sys.path.insert(0, str(root))
    from maxwell_toolkit.estimator import QuoteRequest, estimate_quote, load_policy

    policy = load_policy(root / "config/demo_policy.json")
    result = estimate_quote(QuoteRequest("unstuff", "40ft", 700, 1, 5, False), policy).as_dict()
    artifact = [
        "maxwell.synthetic-workload.v1",
        result["operation"],
        result["container_size"],
        str(result["cartons"]),
        str(result["skus"]),
        str(result["crew_size"]),
        str(result["special_handling"]).lower(),
        result["estimated_worker_hours"],
        result["planned_hours_per_worker"],
        result["billable_worker_hours"],
    ]
    expected = ["maxwell.synthetic-workload.v1", "unstuff", "40ft", "700", "1", "5", "false", "10.750", "2.5", "12.5"]
    if artifact != expected:
        raise SystemExit("Unexpected workload result")
    payload = canonical(artifact)
    fields = [
        DOMAIN,
        "fixed-workload-001",
        "SYNTHETIC_ONLY",
        "read-only-educational-estimator",
        MAXWELL_REV,
        hashlib.sha256(payload).hexdigest(),
    ]
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    signature = key.sign(canonical(fields)).hex()
    # Never serialize the private key; public key is separately supplied to the verifier.
    out.mkdir(parents=True, exist_ok=False)
    (out / "artifact.json").write_bytes(payload)
    (out / "receipt.json").write_bytes(canonical({"fields": fields, "signature": signature}))
    (out / "demo-public-key.txt").write_text(public, encoding="ascii")
    print("MAXWELL_SYNTHETIC_ARTIFACT_SHA256", fields[-1])
    print("Scope: isolated source-level demonstration; no live authorization or pricing.")


if __name__ == "__main__":
    main()
