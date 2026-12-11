"""Exercise authenticated envelopes between pinned synthetic peer implementations."""

import importlib.util
import json
import secrets
import sys
from pathlib import Path


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError("missing module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    if len(sys.argv) != 2:
        raise SystemExit("Specify pinned peer checkout")
    root = Path(__file__).resolve().parents[1]
    auth = load("neural_auth", root / "scripts/neural_auth_transport.py")
    receiver = load("orqevia_peer", root / "research/neural_fabric_peer.py")
    sender = load("portal_peer", Path(sys.argv[1]) / "research/neural_fabric_peer.py")
    assert (sender.REPOSITORY, receiver.REPOSITORY) == ("the-portal", "orqevia")
    assert sender.MODEL == receiver.MODEL == auth.MODEL
    key = secrets.token_bytes(32)
    session = secrets.token_hex(16)
    signing = auth.Channel(key, sender.REPOSITORY, receiver.REPOSITORY, session)
    verifying = auth.Channel(key, sender.REPOSITORY, receiver.REPOSITORY, session)
    correct = accepted = replay_rejected = 0
    for q in range(1, 33):
        envelope = sender.send(q, receiver.REPOSITORY)
        wire = signing.sign(envelope["activation"], 100)
        verified = verifying.verify(wire, 100)
        assert verified == envelope
        accepted += 1
        for capacity in (3, 7, 11, 15, 19, 23, 27, 31):
            correct += int(receiver.receive(verified, capacity) == (q <= capacity))
        try:
            verifying.verify(wire, 100)
        except ValueError:
            replay_rejected += 1
        else:
            raise AssertionError("replay accepted")
    assert (accepted, replay_rejected, correct) == (32, 32, 253)
    print(
        json.dumps(
            {
                "authenticated_messages": accepted,
                "replays_rejected": replay_rejected,
                "correct": correct,
                "cases": 256,
                "production_qualified": False,
                "scope": "pinned synthetic peer modules, ephemeral key, single process",
            }
        )
    )


if __name__ == "__main__":
    main()
