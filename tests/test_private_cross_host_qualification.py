"""Offline safety-boundary checks; no private or public network connections."""

import importlib
import socket
import struct
import time
from pathlib import Path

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
