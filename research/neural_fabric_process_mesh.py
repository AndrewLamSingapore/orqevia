"""Exercise authenticated peer handoffs across separate local Python processes."""

import hashlib
import importlib.util
import itertools
import json
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

NOW = 1800000000


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("missing module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def peer(root, name, mesh):
    folder = root / ("orqevia" if name == "orqevia" else f"peer-{name}")
    return mesh.load(name, folder / "research/neural_fabric_peer.py")


def worker(root, mode):
    request = json.load(sys.stdin)
    mesh = load("mesh", root / "orqevia/scripts/neural_fabric_full_mesh.py")
    auth = load("auth", root / "auth-source/scripts/neural_auth_transport.py")
    admission = load("admission", root / "orqevia/research/neural_auth_durable_integration.py")
    policy, key = request["policy"], bytes.fromhex(request["key"])
    source, target = policy["issuer"], policy["recipient"]
    assert source in mesh.NAMES and target in mesh.NAMES and source != target
    assert auth.MODEL == mesh.MODEL == policy["model_revision"]
    if mode == "send":
        module = peer(root, source, mesh)
        sender = auth.Channel(key, source, target, policy["session"])
        packets = [sender.sign(module.send(q, target)["activation"], NOW).hex() for q in range(1, 33)]
        result = {"packets": packets}
    else:
        module = peer(root, target, mesh)
        path = Path(request["store"])
        results = []
        for wire in request["packets"]:
            packet = bytes.fromhex(wire)
            status = admission.receive(auth, path, packet, key, policy, NOW)
            decisions = []
            if status == "ADMITTED":
                verified = auth.Channel(key, source, target, policy["session"]).verify(packet, NOW)
                decisions = [module.receive(verified, c) for c in mesh.CAPACITIES]
            results.append({"status": status, "decisions": decisions})
        result = {"results": results}
    print(json.dumps(result, sort_keys=True))


def invoke(root, mode, request):
    # Test-only key travels through stdin; never placed in argv, logs or reports.
    completed = subprocess.run(
        [sys.executable, "-I", "-B", str(Path(__file__).resolve()), str(root), mode],
        input=json.dumps(request),
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
    )
    return json.loads(completed.stdout)


def main(root):
    mesh = load("mesh", root / "orqevia/scripts/neural_fabric_full_mesh.py")
    admission = load("admission", root / "orqevia/research/neural_auth_durable_integration.py")
    assert mesh.MODEL == load("auth", root / "auth-source/scripts/neural_auth_transport.py").MODEL
    digests = {}
    for name in mesh.NAMES:
        folder = root / ("orqevia" if name == "orqevia" else f"peer-{name}")
        digests[name] = hashlib.sha256((folder / "research/neural_fabric_peer.py").read_bytes()).hexdigest()
    results = []
    with tempfile.TemporaryDirectory() as directory:
        stores = {name: Path(directory) / f"{name}.sqlite" for name in mesh.NAMES}
        for path in stores.values():
            admission.baseline.initialize(path)
        for source, target in itertools.permutations(mesh.NAMES, 2):
            request = {
                "key": secrets.token_hex(32),
                "policy": {
                    "enabled": True,
                    "issuer": source,
                    "recipient": target,
                    "session": secrets.token_hex(16),
                    "grant_id": "synthetic-peer-process-grant",
                    "scope": "synthetic-read-only",
                    "model_revision": mesh.MODEL,
                    "codec": "float32-pair-le",
                    "expires_at": NOW + 120,
                },
                "store": str(stores[target]),
            }
            packets = invoke(root, "send", request)["packets"]
            assert len(packets) == 32 and len(set(packets)) == 32
            request["packets"] = packets
            received = invoke(root, "receive", request)["results"]
            assert len(received) == 32 and all(row["status"] == "ADMITTED" for row in received)
            correct = 0
            for quantity, row in enumerate(received, 1):
                assert len(row["decisions"]) == len(mesh.CAPACITIES)
                correct += sum(
                    int(value == (quantity <= capacity))
                    for value, capacity in zip(row["decisions"], mesh.CAPACITIES, strict=True)
                )
            assert correct == 253
            restarted = invoke(root, "receive", request)["results"]
            assert restarted == [{"status": "REPLAY", "decisions": []}] * 32
            wrong_key = dict(request, key=secrets.token_hex(32), packets=packets[:1])
            assert invoke(root, "receive", wrong_key)["results"] == [{"status": "AUTH_REJECTED", "decisions": []}]
            results.append(
                {
                    "source": source,
                    "target": target,
                    "admitted": len(received),
                    "restart_replays_rejected": len(restarted),
                    "wrong_key_rejected": 1,
                    "correct": correct,
                    "cases": 256,
                }
            )
    print(
        json.dumps(
            {
                "scope": "separate local subprocesses, stdin/stdout transport, disposable receiver databases",
                "production_qualified": False,
                "all_process_gates": True,
                "directions": len(results),
                "source_sha256": digests,
                "auth_revision": admission.AUTH_REVISION,
                "unique_semantic_cases": 256,
                "totals": {
                    name: sum(row[name] for row in results)
                    for name in ("admitted", "restart_replays_rejected", "wrong_key_rejected", "correct", "cases")
                },
                "results": results,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve(strict=True)
    if len(sys.argv) == 2:
        main(root)
    elif len(sys.argv) == 3 and sys.argv[2] in ("send", "receive"):
        worker(root, sys.argv[2])
    else:
        raise SystemExit("provide workspace and optional worker mode")
