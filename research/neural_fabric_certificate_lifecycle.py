"""Disposable CA revocation and independent HMAC key/session rollover experiment."""

import hashlib
import hmac
import importlib.util
import json
import multiprocessing
import secrets
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "mutual", Path(__file__).with_name("neural_fabric_mutual_tls.py")
)
if spec is None or spec.loader is None:
    raise RuntimeError("missing mutual TLS experiment")
mutual = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mutual)
tls = mutual.tls


def revoke(directory):
    (directory / "index.txt").write_text("", encoding="ascii")
    (directory / "serial").write_text("1000\n", encoding="ascii")
    (directory / "crlnumber").write_text("1000\n", encoding="ascii")
    config = directory / "ca.cnf"
    config.write_text(
        "[ca]\ndefault_ca = test_ca\n[test_ca]\n"
        "database = index.txt\nserial = serial\ncrlnumber = crlnumber\n"
        "certificate = ca.crt\nprivate_key = ca.key\nnew_certs_dir = .\n"
        "default_md = sha256\ndefault_crl_days = 1\n"
        "policy = policy_any\n[policy_any]\ncommonName = supplied\n",
        encoding="ascii",
    )
    for args in (
        ["-revoke", "old.crt", "-crl_reason", "keyCompromise"],
        ["-gencrl", "-out", "client.crl"],
    ):
        subprocess.run(
            ["openssl", "ca", "-batch", "-config", "ca.cnf", *args],
            cwd=directory,
            check=True,
            capture_output=True,
            timeout=20,
        )


def serve(root, directory, store, key, policy, ready, stop):
    tls.server(root, directory, store, key, policy, ready, stop, mutual=True, crl=True)


def main(root):
    admission, auth, mesh = tls.modules(root)
    source = mesh.load("the-portal", root / "peer-the-portal/research/neural_fabric_peer.py")
    old_key, new_key = secrets.token_bytes(32), secrets.token_bytes(32)
    old_policy = {
        "enabled": True,
        "issuer": "the-portal",
        "recipient": "orqevia",
        "session": secrets.token_hex(16),
        "grant_id": "synthetic-old-grant",
        "scope": "synthetic-read-only",
        "model_revision": auth.MODEL,
        "codec": "float32-pair-le",
        "expires_at": tls.NOW + 120,
    }
    new_policy = dict(old_policy, session=secrets.token_hex(16), grant_id="synthetic-new-grant")
    old_sender = auth.Channel(old_key, old_policy["issuer"], old_policy["recipient"], old_policy["session"])
    new_sender = auth.Channel(new_key, new_policy["issuer"], new_policy["recipient"], new_policy["session"])
    activation = source.send(1, "orqevia")["activation"]
    previous = old_sender.sign(activation, tls.NOW)
    ctx = multiprocessing.get_context("spawn")
    tests = {}
    with tempfile.TemporaryDirectory() as temp:
        directory = tls.make_certs(temp)
        mutual.issue(directory, "old", "the-portal")
        mutual.issue(directory, "new", "the-portal")
        store = directory / "admission.sqlite"
        admission.baseline.initialize(store)
        assert admission.receive(auth, store, previous, old_key, old_policy, tls.NOW) == "ADMITTED"
        revoke(directory)

        def launch():
            ready, stop = ctx.Queue(), ctx.Event()
            process = ctx.Process(target=serve, args=(root, directory, store, new_key, new_policy, ready, stop))
            process.start()
            try:
                return process, stop, ready.get(timeout=10)
            except Exception:
                process.terminate()
                process.join()
                raise

        def close(process, stop):
            stop.set()
            process.join(5)
            if process.is_alive():
                process.terminate()
                process.join()
                raise AssertionError("receiver shutdown timeout")
            assert process.exitcode == 0

        def request(port, cert, packet):
            return tls.request(port, mutual.client(directory, cert), "localhost", tls.frame(packet))[0]

        process, stop, port = launch()
        try:
            fresh = new_sender.sign(activation, tls.NOW)
            try:
                request(port, "old", fresh)
            except (OSError, EOFError):
                tests["revoked_certificate_rejected_even_with_current_hmac"] = True
            else:
                tests["revoked_certificate_rejected_even_with_current_hmac"] = False
            stale = old_sender.sign(activation, tls.NOW)
            tests["old_key_session_rejected_with_new_certificate"] = request(port, "new", stale) == {
                "status": "AUTH_REJECTED", "decisions": []
            }
            old_key_new_session = auth.Channel(
                old_key, new_policy["issuer"], new_policy["recipient"], new_policy["session"]
            )
            tests["old_key_rejected_under_new_session"] = request(
                port, "new", old_key_new_session.sign(activation, tls.NOW)
            ) == {"status": "AUTH_REJECTED", "decisions": []}
            body = dict(json.loads(previous)["body"], session=new_policy["session"])
            mac = hmac.new(new_key, auth.canonical(body), hashlib.sha256).hexdigest()
            rebound = auth.canonical({"body": body, "mac": mac})
            tests["old_nonce_conflict_under_rotated_key"] = request(port, "new", rebound) == {
                "status": "NONCE_CONFLICT", "decisions": []
            }
            response = request(port, "new", fresh)
            tests["new_certificate_and_key_admitted"] = (
                response["status"] == "ADMITTED"
                and response["decisions"] == [1 <= c for c in mesh.CAPACITIES]
            )
        finally:
            close(process, stop)
        process, stop, port = launch()
        try:
            tests["rotated_key_restart_replay"] = request(port, "new", fresh) == {
                "status": "REPLAY", "decisions": []
            }
        finally:
            close(process, stop)
    assert all(tests.values())
    print(
        json.dumps(
            {
                "scope": "local signed CRL leaf enforcement and offline preprovisioned key/session rollover",
                "production_qualified": False,
                "all_lifecycle_gates": True,
                "tests": tests,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
