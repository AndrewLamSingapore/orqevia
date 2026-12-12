"""Connect pinned synthetic HMAC verification to offline durable replay admission."""

import hashlib
import hmac
import importlib.util
import json
import multiprocessing
import secrets
import struct
import sys
import tempfile
from pathlib import Path

AUTH_REVISION = "2e39db932b12b2788c18a00b2656e77aee5cd831"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ValueError("missing module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


baseline = load("replay", Path(__file__).with_name("neural_replay_admission_baseline.py"))


def receive(auth, path, packet, key, policy, now):
    """No external entry point: policy and key are independently provisioned."""
    try:
        if type(policy) is not dict or policy.get("enabled") is not True:
            return "DENIED"
        channel = auth.Channel(key, policy["issuer"], policy["recipient"], policy["session"])
        verified = channel.verify(packet, now)
        # Only parse nonce and timestamps after the pinned verifier authenticates
        # these exact signed bytes. The envelope verifier rejects duplicates.
        body = json.loads(packet, object_pairs_hook=auth.unique_pairs)["body"]
        if verified["model"] != policy["model_revision"] or body["scope"] != auth.SCOPE:
            return "DENIED"
        payload = bytes.fromhex(verified["activation"])
        metadata = {
            "issuer": verified["source"],
            "recipient": verified["target"],
            "session": body["session"],
            "grant_id": policy["grant_id"],
            "nonce": body["nonce"],
            "scope": "synthetic-read-only",
            "model_revision": verified["model"],
            "codec": "float32-pair-le",
            "payload_sha256": baseline.digest(payload),
            "issued_at": body["issued"],
            "expires_at": body["expires"],
        }
        return baseline.admit(path, metadata, payload, policy, now)
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError):
        return "AUTH_REJECTED"


def worker(auth_path, path, packet, key, policy, now, start, output):
    auth = load("auth", auth_path)
    start.wait(10)
    output.put(receive(auth, path, packet, key, policy, now))


def run(auth_path):
    auth = load("auth", auth_path)
    now = 1800000000
    key = secrets.token_bytes(32)
    policy = {
        "enabled": True,
        "issuer": "synthetic-source",
        "recipient": "synthetic-target",
        "session": secrets.token_hex(16),
        "grant_id": "fictional-grant",
        "scope": "synthetic-read-only",
        "model_revision": auth.MODEL,
        "codec": "float32-pair-le",
        "expires_at": now + 120,
    }
    sender = auth.Channel(key, policy["issuer"], policy["recipient"], policy["session"])
    tests = {}

    def check(name, actual, expected):
        tests[name] = {"actual": actual, "expected": expected, "passed": actual == expected}

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "admission.sqlite"
        baseline.initialize(path)
        activation = struct.pack("<2f", 0.25, -0.5).hex()
        packet = sender.sign(activation, now)
        check("authenticated_admission", receive(auth, path, packet, key, policy, now), "ADMITTED")
        check("new_verifier_replay", receive(auth, path, packet, key, policy, now), "REPLAY")
        tampered = json.loads(packet)
        tampered["body"]["activation"] = struct.pack("<2f", 0.5, 0.5).hex()
        check(
            "tampered_activation",
            receive(auth, path, auth.canonical(tampered), key, policy, now),
            "AUTH_REJECTED",
        )
        check("wrong_key", receive(auth, path, packet, secrets.token_bytes(32), policy, now), "AUTH_REJECTED")
        check(
            "wrong_session",
            receive(auth, path, packet, key, dict(policy, session="other"), now),
            "AUTH_REJECTED",
        )
        check(
            "wrong_recipient",
            receive(auth, path, packet, key, dict(policy, recipient="other"), now),
            "AUTH_REJECTED",
        )
        check(
            "wrong_model_policy",
            receive(auth, path, packet, key, dict(policy, model_revision="b" * 64), now),
            "DENIED",
        )
        check("revoked_policy", receive(auth, path, packet, key, dict(policy, enabled=False), now), "DENIED")
        check("expired", receive(auth, path, packet, key, policy, now + 30), "AUTH_REJECTED")
        check("future_packet", receive(auth, path, packet, key, policy, now - 1), "AUTH_REJECTED")
        older = sender.sign(activation, now - 2)
        check("durable_clock_rollback", receive(auth, path, older, key, policy, now - 1), "CLOCK_ROLLBACK")
        # Reuse a nonce in a separately authenticated session with test-only keys.
        # The issuer-wide unique key must reject it, and the receipt binding must differ.
        other_policy = dict(policy, session=secrets.token_hex(16))
        other_key = secrets.token_bytes(32)
        other_body = dict(json.loads(packet)["body"], session=other_policy["session"])
        other_mac = hmac.new(other_key, auth.canonical(other_body), hashlib.sha256).hexdigest()
        other_packet = auth.canonical({"body": other_body, "mac": other_mac})
        check(
            "cross_session_nonce_conflict",
            receive(auth, path, other_packet, other_key, other_policy, now),
            "NONCE_CONFLICT",
        )
        check("malformed_policy", receive(auth, path, packet, key, None, now), "DENIED")
        check("malformed_packet", receive(auth, path, b"[" * 1500, key, policy, now), "AUTH_REJECTED")
        fresh = sender.sign(activation, now)
        check(
            "expired_grant",
            receive(auth, path, fresh, key, dict(policy, expires_at=now + 1), now),
            "DENIED",
        )
        check(
            "missing_store",
            receive(auth, Path(directory) / "missing.sqlite", fresh, key, policy, now),
            "STORE_UNAVAILABLE",
        )
        ctx = multiprocessing.get_context("spawn")
        start, output = ctx.Event(), ctx.Queue()
        processes = [
            ctx.Process(target=worker, args=(auth_path, path, fresh, key, policy, now, start, output))
            for _ in range(4)
        ]
        for process in processes:
            process.start()
        start.set()
        try:
            observed = sorted(output.get(timeout=15) for _ in processes)
            check("authenticated_four_process_race", observed, ["ADMITTED", "REPLAY", "REPLAY", "REPLAY"])
        finally:
            for process in processes:
                process.join(5)
                if process.is_alive():
                    process.terminate()
                    process.join()
        check("restart_replay", receive(auth, path, fresh, key, policy, now), "REPLAY")
    passed = all(row["passed"] for row in tests.values())
    print(
        json.dumps(
            {
                "scope": "local pinned HMAC envelope to durable replay admission; no network or effects",
                "auth_source_revision": AUTH_REVISION,
                "all_integration_gates": passed,
                "production_qualified": False,
                "tests": tests,
            },
            sort_keys=True,
        )
    )
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("provide pinned verifier source path")
    run(Path(sys.argv[1]))
