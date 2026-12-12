"""Offline safety-boundary checks; no private or public network connections."""

import importlib
import json
import os
import secrets
import socket
import struct
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest


@pytest.fixture
def harness(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "research"))
    return importlib.import_module("neural_fabric_private_cross_host")


@pytest.mark.parametrize("address", ["10.1.2.3", "172.16.4.5", "192.168.1.10"])
def test_accept_explicit_private_ipv4(harness, address):
    assert harness.private_ip(address) == address


@pytest.mark.parametrize(
    "address",
    ["0.0.0.0", "127.0.0.1", "169.254.1.1", "8.8.8.8", "100.64.0.1", "172.32.0.1", "::1", "localhost"],
)
def test_reject_non_private_bind_or_destination(harness, address):
    with pytest.raises(ValueError):
        harness.private_ip(address)


@pytest.mark.parametrize("size", [0, 2049, 2**32 - 1])
def test_frame_limit_before_payload(harness, size):
    left, right = socket.socketpair()
    with left, right:
        left.sendall(struct.pack("!I", size))
        with pytest.raises(ValueError, match="frame size"):
            harness.read_frame(right, time.monotonic() + 1)


def test_frame_acceptance_and_truncation(harness):
    left, right = socket.socketpair()
    with left, right:
        left.sendall(harness.frame(b"synthetic"))
        assert harness.read_frame(right, time.monotonic() + 1) == b"synthetic"
        left.sendall(struct.pack("!I", 4) + b"x")
        left.shutdown(socket.SHUT_WR)
        with pytest.raises(EOFError, match="truncated"):
            harness.read_frame(right, time.monotonic() + 1)


def test_expired_frame_deadline(harness):
    left, right = socket.socketpair()
    with left, right:
        with pytest.raises(TimeoutError):
            harness.read_frame(right, time.monotonic() - 1)


@pytest.mark.parametrize("address", [167838211, True, None, ["10.1.2.3"]])
def test_reject_non_string_endpoint(harness, address):
    with pytest.raises(ValueError, match="address string"):
        harness.private_ip(address)


def test_local_mtls_and_restart(harness, monkeypatch, tmp_path):
    """Real local sockets with explicit test-only loopback; never attest two hosts."""
    workspace = os.environ.get("ORQEVIA_CROSS_HOST_TEST_WORKSPACE")
    if not workspace:
        pytest.skip("dedicated qualification workflow supplies pinned peer checkouts")
    root = Path(workspace).resolve(strict=True)
    harness.check_revision(root / "auth-source", "2e39db932b12b2788c18a00b2656e77aee5cd831")
    harness.check_revision(root / "peer-the-portal", harness.PORTAL_REVISION)
    admission, auth, mesh = harness.modules(root)
    tls = importlib.import_module("neural_fabric_loopback_tls")
    mutual = importlib.import_module("neural_fabric_mutual_tls")
    directory = tls.make_certs(tmp_path)
    mutual.issue(directory, "client", "the-portal")
    store = directory / "test.sqlite"
    admission.baseline.initialize(store)
    args = SimpleNamespace(root=root, credentials=directory, store=store, packet=directory / "packet")
    policy = {
        "enabled": True,
        "issuer": "the-portal",
        "recipient": "orqevia",
        "session": secrets.token_hex(16),
        "grant_id": "synthetic-local-test",
        "scope": "synthetic-read-only",
        "model_revision": auth.MODEL,
        "codec": "float32-pair-le",
        "expires_at": int(time.time()) + 120,
    }
    key = secrets.token_bytes(32)
    ready = threading.Event()
    receipts = []

    def capture(value, **kwargs):
        record = json.loads(value)
        if record.get("ready"):
            ready.set()
        else:
            receipts.append(record)

    monkeypatch.setattr(harness, "print", capture, raising=False)

    def exchange(server_mode, client_mode):
        ready.clear()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        # Call the internal transport functions directly with loopback test endpoints.
        # Production CLI provisioning remains strictly RFC1918-only.
        config = ("127.0.0.1", "127.0.0.1", port, key, policy)
        server_args = SimpleNamespace(**vars(args), mode=server_mode)
        client_args = SimpleNamespace(**vars(args), mode=client_mode)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(harness.serve, server_args, admission, auth, mesh, config)
            assert ready.wait(5), "local TLS listener did not become ready"
            harness.probe(client_args, auth, mesh, config)
            future.result(timeout=5)

    exchange("serve", "probe")
    exchange("serve-replay", "replay")
    assert len(receipts) == 4
    for receipt in receipts:
        expected = ["REPLAY"] if receipt["role"] in ("serve-replay", "replay") else list(harness.EXPECTED)
        assert receipt["statuses"] == expected
        assert set(receipt["tls"]) <= {"TLSv1.2", "TLSv1.3"} and receipt["tls"]
        assert receipt["production_qualified"] is False
        assert receipt["independent_host_attestation"] is False
