"""Fixed synthetic Genesis experiment adapter; no live research or external observations."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

REVISION = "0282dd1166621aef59b505a3a533113fdebd0758"
LIMIT = (
    "Exploratory numerical comparison only; no inference of intention, lost civilisation or statistical significance."
)


def canonical(value):
    return json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Specify pinned Genesis checkout and new output directory")
    root = Path(sys.argv[1]).resolve(strict=True)
    out = Path(sys.argv[2]).resolve()
    if git(root, "rev-parse", "HEAD") != REVISION or git(root, "status", "--porcelain"):
        raise SystemExit("Require clean pinned Genesis checkout")
    # Run the actual offline registry experiment with invented dimensions, not archaeological measurements.
    command = [
        sys.executable,
        "-I",
        "-B",
        str(root / "labs/evidence/registry.py"),
        "experiment",
        "--height",
        "100",
        "--side",
        "200",
        "--scale",
        "1000",
    ]
    first = json.loads(subprocess.check_output(command, timeout=20))
    second = json.loads(subprocess.check_output(command, timeout=20))
    if first != second:
        raise SystemExit("Experiment not reproducible")
    expected = {
        "height_m": 100,
        "base_side_m": 200,
        "scale": 1000,
        "scaled_height_km": 100,
        "scaled_perimeter_km": 800,
        "interpretation": LIMIT,
    }
    if any(first.get(k) != v for k, v in expected.items()):
        raise SystemExit("Unexpected experiment result")
    artifact = [
        "genesis.synthetic-experiment.v1",
        str(int(first["height_m"])),
        str(int(first["base_side_m"])),
        str(int(first["scale"])),
        str(int(first["scaled_height_km"])),
        str(int(first["scaled_perimeter_km"])),
        first["interpretation"],
    ]
    payload = canonical(artifact)
    fields = [
        "orqevia.genesis.synthetic-receipt.v1",
        "fixed-scale-experiment-001",
        "SYNTHETIC_ONLY",
        "read-only-numerical-experiment",
        REVISION,
        hashlib.sha256(payload).hexdigest(),
    ]
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    receipt = {"fields": fields, "signature": key.sign(canonical(fields)).hex()}
    out.mkdir(parents=True, exist_ok=False)
    (out / "artifact.json").write_bytes(payload)
    (out / "receipt.json").write_bytes(canonical(receipt))
    (out / "demo-public-key.txt").write_text(public, encoding="ascii")
    print("GENESIS_SYNTHETIC_ARTIFACT_SHA256", fields[-1])


if __name__ == "__main__":
    main()
