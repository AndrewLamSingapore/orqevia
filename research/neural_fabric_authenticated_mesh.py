"""Authenticate all directed pinned synthetic peer handoffs before local evaluation."""

import hashlib
import importlib.util
import itertools
import json
import secrets
import sys
import tempfile
from pathlib import Path


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("missing module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    if len(sys.argv) != 2:
        raise SystemExit("provide checkout workspace")
    root = Path(sys.argv[1]).resolve(strict=True)
    mesh = load("mesh", root / "orqevia/scripts/neural_fabric_full_mesh.py")
    admission = load("admission", root / "orqevia/research/neural_auth_durable_integration.py")
    auth = load("auth", root / "auth-source/scripts/neural_auth_transport.py")
    assert auth.MODEL == mesh.MODEL
    modules, digests = {}, {}
    for name in mesh.NAMES:
        folder = root / ("orqevia" if name == "orqevia" else f"peer-{name}")
        path = folder / "research/neural_fabric_peer.py"
        modules[name] = mesh.load(name, path)
        digests[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    results = []
    now = 1800000000
    with tempfile.TemporaryDirectory() as directory:
        stores = {name: Path(directory) / f"{name}.sqlite" for name in mesh.NAMES}
        for path in stores.values():
            admission.baseline.initialize(path)
        for source, target in itertools.permutations(mesh.NAMES, 2):
            key = secrets.token_bytes(32)
            session = secrets.token_hex(16)
            policy = {
                "enabled": True,
                "issuer": source,
                "recipient": target,
                "session": session,
                "grant_id": "synthetic-peer-grant",
                "scope": "synthetic-read-only",
                "model_revision": auth.MODEL,
                "codec": "float32-pair-le",
                "expires_at": now + 120,
            }
            sender = auth.Channel(key, source, target, session)
            counts = {"admitted": 0, "replay_rejected": 0, "correct": 0, "negative_rejected": 0}
            for quantity in range(1, 33):
                original = modules[source].send(quantity, target)
                packet = sender.sign(original["activation"], now)
                status = admission.receive(auth, stores[target], packet, key, policy, now)
                if status != "ADMITTED":
                    raise AssertionError(f"admission failed: {source} -> {target}: {status}")
                counts["admitted"] += 1
                # Reconstruct only from the authenticated packet, never from the original sender object.
                verified = auth.Channel(key, source, target, session).verify(packet, now)
                assert verified == original
                for capacity in mesh.CAPACITIES:
                    counts["correct"] += int(modules[target].receive(verified, capacity) == (quantity <= capacity))
                status = admission.receive(auth, stores[target], packet, key, policy, now)
                if status != "REPLAY":
                    raise AssertionError("replay accepted")
                counts["replay_rejected"] += 1
            fresh = sender.sign(original["activation"], now)
            altered = json.loads(fresh)
            altered["body"]["activation"] = "0000000000000000"
            cases = (
                (auth.canonical(altered), key, policy, now, "AUTH_REJECTED"),
                (fresh, secrets.token_bytes(32), policy, now, "AUTH_REJECTED"),
                (fresh, key, dict(policy, session="wrong"), now, "AUTH_REJECTED"),
                (fresh, key, dict(policy, enabled=False), now, "DENIED"),
                (fresh, key, policy, now + 30, "AUTH_REJECTED"),
            )
            for wire, test_key, grant, clock, expected in cases:
                actual = admission.receive(auth, stores[target], wire, test_key, grant, clock)
                if actual != expected:
                    raise AssertionError(f"negative case: {actual} != {expected}")
                counts["negative_rejected"] += 1
            assert counts == {"admitted": 32, "replay_rejected": 32, "correct": 253, "negative_rejected": 5}
            results.append({"source": source, "target": target, **counts, "cases": 256})
    print(
        json.dumps(
            {
                "scope": "pinned synthetic peers, authenticated local handoffs, per-recipient SQLite store, one host/process",
                "production_qualified": False,
                "directions": len(results),
                "unique_semantic_cases": 256,
                "source_sha256": digests,
                "auth_revision": admission.AUTH_REVISION,
                "all_admission_gates": True,
                "totals": {
                    name: sum(row[name] for row in results)
                    for name in ("admitted", "replay_rejected", "negative_rejected", "correct", "cases")
                },
                "results": results,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
