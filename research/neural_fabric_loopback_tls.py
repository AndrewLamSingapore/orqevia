"""Bounded loopback TLS qualification for the existing synthetic neural protocol."""

import importlib.util
import json
import multiprocessing
import secrets
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

NOW = 1800000000
MAX_PACKET = 2048


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("missing module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def modules(root):
    admission = load("admission", root / "orqevia/research/neural_auth_durable_integration.py")
    auth = load("auth", root / "auth-source/scripts/neural_auth_transport.py")
    mesh = load("mesh", root / "orqevia/scripts/neural_fabric_full_mesh.py")
    return admission, auth, mesh


def make_certs(directory):
    directory = Path(directory)
    args = [
        [
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            "ca.key",
            "-out",
            "ca.crt",
            "-days",
            "1",
            "-subj",
            "/CN=Disposable Test CA",
            "-addext",
            "basicConstraints=critical,CA:TRUE",
        ],
        [
            "req",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            "server.key",
            "-out",
            "server.csr",
            "-subj",
            "/CN=localhost",
        ],
        [
            "x509",
            "-req",
            "-in",
            "server.csr",
            "-CA",
            "ca.crt",
            "-CAkey",
            "ca.key",
            "-CAcreateserial",
            "-out",
            "server.crt",
            "-days",
            "1",
            "-extfile",
            "server.ext",
        ],
    ]
    (directory / "server.ext").write_text(
        "basicConstraints=critical,CA:FALSE\nsubjectAltName=DNS:localhost,IP:127.0.0.1\n"
        "extendedKeyUsage=serverAuth\nkeyUsage=critical,digitalSignature,keyEncipherment\n",
        encoding="ascii",
    )
    for command in args:
        subprocess.run(["openssl", *command], cwd=directory, check=True, capture_output=True, timeout=20)
    return directory


def read_exact(sock, size):
    data = bytearray()
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise EOFError("truncated frame")
        data.extend(chunk)
    return bytes(data)


def frame(payload):
    return struct.pack("!I", len(payload)) + payload


def server(root, directory, store, key, policy, ready, stop, mutual=False, crl=False):
    admission, auth, mesh = modules(root)
    peer = mesh.load("orqevia", root / "orqevia/research/neural_fabric_peer.py")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(directory / "server.crt", directory / "server.key")
    if mutual:
        tls.load_verify_locations(cafile=str(directory / "ca.crt"))
        tls.verify_mode = ssl.CERT_REQUIRED
        if crl:
            tls.load_verify_locations(cafile=str(directory / "client.crl"))
            tls.verify_flags |= ssl.VERIFY_CRL_CHECK_LEAF
    elif crl:
        raise ValueError("CRL requires mutual TLS")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(4)
        listener.settimeout(0.2)
        ready.put(listener.getsockname()[1])
        for _ in range(64):
            if stop.is_set():
                break
            try:
                raw, _ = listener.accept()
            except TimeoutError:
                continue
            with raw:
                raw.settimeout(2)
                try:
                    with tls.wrap_socket(raw, server_side=True) as conn:
                        size = struct.unpack("!I", read_exact(conn, 4))[0]
                        if not 1 <= size <= MAX_PACKET:
                            raise ValueError("invalid frame size")
                        packet = read_exact(conn, size)
                        if mutual:
                            expected = (("URI", "urn:orqevia:peer:" + policy["issuer"]),)
                            presented = conn.getpeercert().get("subjectAltName", ())
                            if presented != expected:
                                rejection = {"status": "IDENTITY_REJECTED", "decisions": []}
                                conn.sendall(frame(json.dumps(rejection).encode("ascii")))
                                continue
                        status = admission.receive(auth, store, packet, key, policy, NOW)
                        decisions = []
                        if status == "ADMITTED":
                            verified = auth.Channel(
                                key, policy["issuer"], policy["recipient"], policy["session"]
                            ).verify(packet, NOW)
                            decisions = [peer.receive(verified, c) for c in mesh.CAPACITIES]
                        conn.sendall(frame(json.dumps({"status": status, "decisions": decisions}).encode("ascii")))
                except (OSError, EOFError, ValueError):
                    continue


def request(port, context, hostname, wire):
    with socket.create_connection(("127.0.0.1", port), timeout=3) as raw:
        with context.wrap_socket(raw, server_hostname=hostname) as conn:
            conn.sendall(wire)
            size = struct.unpack("!I", read_exact(conn, 4))[0]
            if not 1 <= size <= MAX_PACKET:
                raise ValueError("invalid response size")
            return json.loads(read_exact(conn, size)), conn.version()


def main(root):
    admission, auth, mesh = modules(root)
    source = mesh.load("the-portal", root / "peer-the-portal/research/neural_fabric_peer.py")
    key = secrets.token_bytes(32)
    policy = {
        "enabled": True,
        "issuer": "the-portal",
        "recipient": "orqevia",
        "session": secrets.token_hex(16),
        "grant_id": "synthetic-loopback-grant",
        "scope": "synthetic-read-only",
        "model_revision": auth.MODEL,
        "codec": "float32-pair-le",
        "expires_at": NOW + 120,
    }
    sender = auth.Channel(key, policy["issuer"], policy["recipient"], policy["session"])
    ctx = multiprocessing.get_context("spawn")
    tests = {}
    versions = set()
    with tempfile.TemporaryDirectory() as temp:
        directory = make_certs(temp)
        store = directory / "admission.sqlite"
        admission.baseline.initialize(store)
        trusted = ssl.create_default_context(cafile=str(directory / "ca.crt"))
        trusted.minimum_version = ssl.TLSVersion.TLSv1_2
        untrusted = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

        def launch():
            ready, stop = ctx.Queue(), ctx.Event()
            process = ctx.Process(target=server, args=(root, directory, store, key, policy, ready, stop))
            process.start()
            try:
                port = ready.get(timeout=10)
            except Exception:
                process.terminate()
                process.join()
                raise
            return process, stop, port

        def close(process, stop):
            stop.set()
            process.join(5)
            if process.is_alive():
                process.terminate()
                process.join()
                raise AssertionError("server shutdown timeout")
            if process.exitcode != 0:
                raise AssertionError("server exited unsuccessfully")

        def rejected(name, callback, exception):
            try:
                callback()
            except exception:
                tests[name] = True
            else:
                tests[name] = False

        packets = [sender.sign(source.send(q, "orqevia")["activation"], NOW) for q in range(1, 33)]
        process, stop, port = launch()
        correct = 0
        try:
            rejected(
                "untrusted_ca",
                lambda: request(port, untrusted, "localhost", frame(packets[0])),
                ssl.SSLCertVerificationError,
            )
            rejected(
                "wrong_hostname",
                lambda: request(port, trusted, "wrong.invalid", frame(packets[0])),
                ssl.SSLCertVerificationError,
            )
            rejected(
                "oversize_frame",
                lambda: request(port, trusted, "localhost", struct.pack("!I", MAX_PACKET + 1)),
                (OSError, EOFError),
            )
            rejected(
                "truncated_frame",
                lambda: request(port, trusted, "localhost", struct.pack("!I", 32) + b"x"),
                (OSError, EOFError),
            )
            altered = json.loads(packets[0])
            altered["body"]["activation"] = "0000000000000000"
            response, version = request(port, trusted, "localhost", frame(auth.canonical(altered)))
            tests["tampered_message"] = response == {"status": "AUTH_REJECTED", "decisions": []}
            for quantity, packet in enumerate(packets, 1):
                response, version = request(port, trusted, "localhost", frame(packet))
                versions.add(version)
                assert response["status"] == "ADMITTED"
                correct += sum(
                    int(prediction == (quantity <= capacity))
                    for prediction, capacity in zip(response["decisions"], mesh.CAPACITIES, strict=True)
                )
            tests["all_valid_admissions"] = True
            tests["semantic_accuracy_preserved"] = correct == 253
        finally:
            close(process, stop)
        process, stop, port = launch()
        try:
            for packet in packets:
                response, _ = request(port, trusted, "localhost", frame(packet))
                assert response == {"status": "REPLAY", "decisions": []}
            tests["all_restart_replays_rejected"] = True
        finally:
            close(process, stop)
    assert all(tests.values()) and versions <= {"TLSv1.2", "TLSv1.3"}
    print(
        json.dumps(
            {
                "scope": "one pinned peer direction, separate receiver process, loopback TCP/TLS, ephemeral test CA",
                "production_qualified": False,
                "all_tls_gates": True,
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
