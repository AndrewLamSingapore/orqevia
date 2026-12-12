"""Read-only synthetic domain evidence handoffs; no live product decisions."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

DOMAINS = (
    ("maxwell", "maxwell-operations-toolkit", "maxwell-demo-evidence"),
    ("velyqua", "velyqua", "velyqua-demo-evidence"),
    ("portal", "the-portal", "portal-demo-evidence"),
    ("living-worlds", "living-worlds", "living-worlds-demo-evidence"),
    ("genesis", "sky-tablet", "genesis-demo-evidence"),
)
CAPACITIES = (3, 7, 11, 15, 19, 23, 27, 31)


def metric(domain, artifact):
    if domain == "maxwell":
        assert artifact[0] == "maxwell.synthetic-workload.v1"
        return int(artifact[5]), "illustrative crew size"
    if domain == "velyqua":
        assert artifact[0] == "velyqua.synthetic-acquisition.v1"
        assert artifact[2:4] == ["42", "256"]
        return len(artifact[2:4]), "fictional decoded register count"
    if domain == "portal":
        assert artifact["qualification_status"] == "CONCEPTUAL-INFERENCE"
        return len(artifact["uncertainty_labels"]), "uncertainty label count"
    if domain == "living-worlds":
        assert artifact[0] == "living-worlds.synthetic-simulation.v1"
        return int(artifact[2]), "fictional simulation iteration count"
    if domain == "genesis":
        assert artifact[0] == "genesis.synthetic-experiment.v1"
        height, perimeter = int(artifact[4]), int(artifact[5])
        assert height > 0 and perimeter % height == 0
        return perimeter // height, "fictional scaled perimeter/height ratio"
    raise ValueError("unknown domain")


def call(script, *args):
    return json.loads(
        subprocess.check_output(
            [sys.executable, "-I", "-B", str(script), *map(str, args)],
            text=True,
            timeout=10,
        )
    )


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Specify verified receipt root and pinned peer checkout root")
    evidence, peers = map(Path, sys.argv[1:])
    receiver = peers / "peer-orqevia/research/neural_fabric_peer.py"
    records = []
    for domain, slug, folder in DOMAINS:
        root = evidence / folder
        payload = (root / "artifact.json").read_bytes()
        fields = json.loads((root / "receipt.json").read_bytes())["fields"]
        assert fields[2] == "SYNTHETIC_ONLY"
        assert hashlib.sha256(payload).hexdigest() == fields[-1]
        quantity, description = metric(domain, json.loads(payload))
        assert 1 <= quantity <= 32
        sender = peers / f"peer-{slug}/research/neural_fabric_peer.py"
        envelope = call(sender, "--send", quantity, "--target", "orqevia")
        assert envelope["source"] == slug
        assert envelope["target"] == "orqevia"
        correct = 0
        for capacity in CAPACITIES:
            result = call(receiver, "--receive", json.dumps(envelope), "--capacity", capacity)
            exact = quantity <= capacity
            assert result["production_qualified"] is False
            correct += int(result["prediction"] == exact)
            records.append(
                {
                    "domain": domain,
                    "metric": description,
                    "quantity": quantity,
                    "synthetic_capacity": capacity,
                    "neural_prediction": result["prediction"],
                    "deterministic_result": exact,
                    "selected_result": exact,
                    "fallback_disagreement": result["prediction"] != exact,
                    "source_revision": fields[-2],
                    "artifact_sha256": fields[-1],
                    "model": envelope["model"],
                    "production_qualified": False,
                }
            )
        print(f"{domain}: {correct}/{len(CAPACITIES)} learned predictions; exact result retained")
    print(json.dumps({"scope": "synthetic evidence only", "cases": records}, sort_keys=True))


if __name__ == "__main__":
    main()
