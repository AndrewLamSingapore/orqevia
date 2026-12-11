"""Compare all ordered pairs of independently checked-out synthetic peers."""

import hashlib
import importlib.util
import itertools
import json
import sys
from pathlib import Path

NAMES = (
    "orqevia",
    "the-portal",
    "velyqua",
    "living-worlds",
    "sky-tablet",
    "maxwell-operations-toolkit",
    "authority-engine",
    "velyqua-website",
    "AndrewLamSingapore",
    "lam-flask-portfolio",
)
CAPACITIES = (3, 7, 11, 15, 19, 23, 27, 31)
MODEL = "3cdabe32ad4a299ca6ef9ed6247e4384739b3035058d0354ea713586157374ca"


def load(name, path):
    spec = importlib.util.spec_from_file_location("peer_" + name.replace("-", "_"), path)
    if spec is None or spec.loader is None:
        raise RuntimeError("peer module not found")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if module.REPOSITORY != name or module.MODEL != MODEL:
        raise ValueError("peer identity or model mismatch")
    module.self_test()
    return module


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Specify checkout workspace")
    root = Path(sys.argv[1]).resolve(strict=True)
    modules = {}
    digests = {}
    for name in NAMES:
        folder = root / ("orqevia" if name == "orqevia" else f"peer-{name}")
        path = folder / "research/neural_fabric_peer.py"
        modules[name] = load(name, path)
        digests[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    results = []
    for source, target in itertools.permutations(NAMES, 2):
        correct = 0
        for q in range(1, 33):
            envelope = json.loads(json.dumps(modules[source].send(q, target)))
            for c in CAPACITIES:
                prediction = modules[target].receive(envelope, c)
                correct += int(prediction == (q <= c))
        if correct != 253:
            raise AssertionError(f"unexpected result {source} -> {target}: {correct}")
        results.append({"source": source, "target": target, "correct": correct, "cases": 256})
    print(
        json.dumps(
            {
                "scope": "synthetic compatibility; separate module namespaces, one process",
                "production_qualified": False,
                "model": MODEL,
                "unique_cases": 256,
                "directions": len(results),
                "correct": sum(row["correct"] for row in results),
                "cases": sum(row["cases"] for row in results),
                "source_sha256": digests,
                "results": results,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
