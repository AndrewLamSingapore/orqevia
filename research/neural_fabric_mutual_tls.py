"""Verify mutual TLS and application grant identity on a synthetic loopback peer."""

import importlib.util
import json
import multiprocessing
import secrets
import ssl
import subprocess
import sys
import tempfile
from pathlib import Path

spec = importlib.util.spec_from_file_location("loopback", Path(__file__).with_name("neural_fabric_loopback_tls.py"))
if spec is None or spec.loader is None:
    raise RuntimeError("missing loopback research")
tls = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tls)


def issue(directory, name, identity):
    extension = directory / f"{name}.ext"
    extension.write_text(
        "basicConstraints=critical,CA:FALSE\n"
        f"subjectAltName=URI:urn:orqevia:peer:{identity}\n"
        "extendedKeyUsage=clientAuth\nkeyUsage=critical,digitalSignature\n",
        encoding="ascii",
    )
    commands = [
        [
            "req",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            f"{name}.key",
            "-out",
            f"{name}.csr",
            "-subj",
            f"/CN={name}",
        ],
        [
            "x509",
            "-req",
            "-in",
            f"{name}.csr",
            "-CA",
            "ca.crt",
            "-CAkey",
            "ca.key",
            "-CAcreateserial",
            "-out",
            f"{name}.crt",
            "-days",
            "1",
            "-extfile",
            f"{name}.ext",
        ],
    ]
    for command in commands:
        subprocess.run(["openssl", *command], cwd=directory, check=True, capture_output=True, timeout=20)


def client(directory, name=None):
    context = ssl.create_default_context(cafile=str(directory / "ca.crt"))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    if name is not None:
        context.load_cert_chain(directory / f"{name}.crt", directory / f"{name}.key")
    return context


def serve(root, directory, store, key, policy, ready, stop):
    # Top-level spawn target: the dynamically loaded baseline remains inside the worker.
    tls.server(root, directory, store, key, policy, ready, stop, mutual=True)


def main(root):
    admission, auth, mesh = tls.modules(root)
    source = mesh.load("the-portal", root / "peer-the-portal/research/neural_fabric_peer.py")
    key = secrets.token_bytes(32)
    policy = {
        "enabled": True,
        "issuer": "the-portal",
        "recipient": "orqevia",
        "session": secrets.token_hex(16),
        "grant_id": "synthetic-mutual-tls-grant",
        "scope": "synthetic-read-only",
        "model_revision": auth.MODEL,
        "codec": "float32-pair-le",
        "expires_at": tls.NOW + 120,
    }
    sender = auth.Channel(key, policy["issuer"], policy["recipient"], policy["session"])
    packets = [sender.sign(source.send(q, "orqevia")["activation"], tls.NOW) for q in range(1, 33)]
    ctx = multiprocessing.get_context("spawn")
    tests = {}
    with tempfile.TemporaryDirectory() as temp:
        directory = tls.make_certs(temp)
        issue(directory, "client", "the-portal")
        issue(directory, "other", "velyqua")
        issue(directory, "rotated", "the-portal")
        # A self-signed client is not trusted by the receiver's test CA.
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-keyout",
                "untrusted.key",
                "-out",
                "untrusted.crt",
                "-days",
                "1",
                "-subj",
                "/CN=Untrusted Client",
                "-addext",
                "extendedKeyUsage=clientAuth",
                "-addext",
                "subjectAltName=URI:urn:orqevia:peer:the-portal",
            ],
            cwd=directory,
            check=True,
            capture_output=True,
            timeout=20,
        )
        store = directory / "admission.sqlite"
        admission.baseline.initialize(store)

        def launch():
            ready, stop = ctx.Queue(), ctx.Event()
            process = ctx.Process(target=serve, args=(root, directory, store, key, policy, ready, stop))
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

        def request(port, name, packet, hostname="localhost"):
            return tls.request(port, client(directory, name), hostname, tls.frame(packet))

        process, stop, port = launch()
        correct = 0
        versions = set()
        try:
            for name, cert in (("missing_client_certificate", None), ("untrusted_client_certificate", "untrusted")):
                try:
                    request(port, cert, packets[0])
                except (OSError, EOFError):
                    tests[name] = True
                else:
                    tests[name] = False
            response, _ = request(port, "other", packets[0])
            tests["trusted_wrong_peer_identity"] = response == {"status": "IDENTITY_REJECTED", "decisions": []}
            wrong_sender = auth.Channel(
                secrets.token_bytes(32), policy["issuer"], policy["recipient"], policy["session"]
            )
            response, _ = request(port, "client", wrong_sender.sign(source.send(1, "orqevia")["activation"], tls.NOW))
            tests["correct_certificate_wrong_hmac"] = response == {"status": "AUTH_REJECTED", "decisions": []}
            for quantity, packet in enumerate(packets, 1):
                # A freshly issued certificate with the same identity must still require the same HMAC and replay store.
                cert = "client" if quantity <= 16 else "rotated"
                response, version = request(port, cert, packet)
                versions.add(version)
                assert response["status"] == "ADMITTED"
                correct += sum(
                    int(prediction == (quantity <= capacity))
                    for prediction, capacity in zip(response["decisions"], mesh.CAPACITIES, strict=True)
                )
            tests["valid_and_reissued_identity_admitted"] = True
            tests["semantic_accuracy_preserved"] = correct == 253
        finally:
            close(process, stop)
        process, stop, port = launch()
        try:
            for packet in packets:
                response, _ = request(port, "rotated", packet)
                assert response == {"status": "REPLAY", "decisions": []}
            tests["restart_and_certificate_reissue_replays_rejected"] = True
        finally:
            close(process, stop)
    assert all(tests.values()) and versions <= {"TLSv1.2", "TLSv1.3"}
    print(
        json.dumps(
            {
                "scope": "one pinned peer direction; loopback mTLS, test CA, exact client SAN to grant identity, HMAC and durable replay",
                "production_qualified": False,
                "all_mutual_tls_gates": True,
                "admissions": 32,
                "restart_replays_rejected": 32,
                "correct": correct,
                "cases": 256,
                "tls_versions": sorted(versions),
                "tests": tests,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(strict=True))
