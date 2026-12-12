"""Operator-run, bounded private-LAN synthetic mTLS qualification; never production."""

import argparse
import ipaddress
import json
import secrets
import socket
import ssl
import struct
import subprocess
import time
from pathlib import Path

from neural_fabric_loopback_tls import MAX_PACKET, frame, modules

PORTAL_REVISION = "e710100f57f2f316e7960772d3f5215a9f4b6845"
NETWORKS = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
EXPECTED = ("AUTH_REJECTED", "AUTH_REJECTED", "ADMITTED", "REPLAY")


def private_ip(value):
    if type(value) is not str:
        raise ValueError("explicit IPv4 address string required")
    address = ipaddress.IPv4Address(value)
    if not any(address in network for network in NETWORKS) or address in {
        network.network_address for network in NETWORKS
    } | {network.broadcast_address for network in NETWORKS}:
        raise ValueError("explicit RFC1918 IPv4 unicast address required")
    return str(address)


def check_revision(path, revision):
    actual = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "HEAD"], capture_output=True, text=True, check=True, timeout=5
    ).stdout.strip()
    if actual != revision:
        raise ValueError("pinned checkout mismatch")
    dirty = subprocess.run(
        ["git", "-C", str(path), "status", "--porcelain"], capture_output=True, text=True, check=True, timeout=5
    ).stdout
    if dirty:
        raise ValueError("pinned checkout is not clean")


def read_limited(path, limit):
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if not 1 <= len(data) <= limit:
        raise ValueError("invalid file length")
    return data


def provision(args, admission, auth):
    raw = json.loads(read_limited(args.config, 4096), object_pairs_hook=auth.unique_pairs)
    if type(raw) is not dict or set(raw) != {"server_ip", "client_ip", "port", "session", "grant_id", "expires_at"}:
        raise ValueError("unexpected configuration fields")
    server_ip, client_ip = private_ip(raw["server_ip"]), private_ip(raw["client_ip"])
    port = raw["port"]
    if server_ip == client_ip or type(port) is not int or not 1024 <= port <= 65535:
        raise ValueError("distinct private endpoints and nonprivileged port required")
    for name in ("session", "grant_id"):
        if not isinstance(raw[name], str) or not admission.baseline.IDENTIFIER.fullmatch(raw[name]):
            raise ValueError("invalid grant identifier")
    now = int(time.time())
    if type(raw["expires_at"]) is not int or not now + 1 <= raw["expires_at"] <= now + 600:
        raise ValueError("grant must expire within ten minutes")
    key = read_limited(args.credentials / "directional.key", 32)
    if len(key) != 32:
        raise ValueError("32-byte disposable key required")
    policy = {
        "enabled": True,
        "issuer": "the-portal",
        "recipient": "orqevia",
        "session": raw["session"],
        "grant_id": raw["grant_id"],
        "scope": "synthetic-read-only",
        "model_revision": auth.MODEL,
        "codec": "float32-pair-le",
        "expires_at": raw["expires_at"],
    }
    return server_ip, client_ip, port, key, policy


def read_frame(conn, deadline):
    def exact(size):
        data = bytearray()
        while len(data) < size:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("frame deadline")
            conn.settimeout(remaining)
            part = conn.recv(size - len(data))
            if not part:
                raise EOFError("truncated frame")
            data.extend(part)
        return bytes(data)

    size = struct.unpack("!I", exact(4))[0]
    if not 1 <= size <= MAX_PACKET:
        raise ValueError("invalid frame size")
    return exact(size)


def server_context(directory):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(directory / "server.crt", directory / "server.key")
    context.load_verify_locations(cafile=str(directory / "ca.crt"))
    context.verify_mode = ssl.CERT_REQUIRED
    return context


def client_context(directory):
    context = ssl.create_default_context(cafile=str(directory / "ca.crt"))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(directory / "client.crt", directory / "client.key")
    return context


def serve(args, admission, auth, mesh, config):
    server_ip, client_ip, port, key, policy = config
    if not args.store.is_file():
        raise ValueError("explicitly provision disposable store first")
    expected = EXPECTED if args.mode == "serve" else ("REPLAY",)
    receiver = mesh.load("orqevia", args.root / "orqevia/research/neural_fabric_peer.py")
    context = server_context(args.credentials)
    statuses = []
    versions = set()
    deadline = time.monotonic() + 60
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind((server_ip, port))
        listener.listen(2)
        print(json.dumps({"ready": True, "mode": args.mode}), flush=True)
        for _ in range(len(expected)):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("listener deadline")
            listener.settimeout(remaining)
            raw, address = listener.accept()
            with raw:
                if address[0] != client_ip:
                    raise ValueError("unexpected source address; stop qualification")
                raw.settimeout(min(3, max(0.01, deadline - time.monotonic())))
                with context.wrap_socket(raw, server_side=True) as conn:
                    if conn.getpeercert().get("subjectAltName", ()) != (("URI", "urn:orqevia:peer:the-portal"),):
                        raise ValueError("client certificate identity mismatch")
                    packet = read_frame(conn, min(deadline, time.monotonic() + 3))
                    now = int(time.time())
                    status = admission.receive(auth, args.store, packet, key, policy, now)
                    decisions = []
                    if status == "ADMITTED":
                        verified = auth.Channel(key, "the-portal", "orqevia", policy["session"]).verify(packet, now)
                        decisions = [receiver.receive(verified, capacity) for capacity in mesh.CAPACITIES]
                    conn.settimeout(3)
                    conn.sendall(frame(json.dumps({"status": status, "decisions": decisions}).encode("ascii")))
                    statuses.append(status)
                    versions.add(conn.version())
    if tuple(statuses) != expected:
        raise ValueError("qualification failed")
    print(
        json.dumps(
            {
                "role": args.mode,
                "statuses": statuses,
                "tls": sorted(versions),
                "production_qualified": False,
                "independent_host_attestation": False,
            },
            sort_keys=True,
        )
    )


def probe(args, auth, mesh, config):
    server_ip, client_ip, port, key, policy = config
    context = client_context(args.credentials)
    channel = auth.Channel(key, "the-portal", "orqevia", policy["session"])
    if args.mode == "probe":
        source = mesh.load("the-portal", args.root / "peer-the-portal/research/neural_fabric_peer.py")
        activation = source.send(1, "orqevia")["activation"]
        now = int(time.time())
        if policy["expires_at"] < now + 60:
            raise ValueError("grant too close to expiry for restart test")
        packet = channel.sign(activation, now, ttl=60)
        altered = json.loads(packet)
        altered["body"]["activation"] = "0000000000000000"
        wrong = auth.Channel(secrets.token_bytes(32), "the-portal", "orqevia", policy["session"])
        wires = (wrong.sign(activation, now), auth.canonical(altered), packet, packet)
        with args.packet.open("xb") as stream:
            stream.write(packet)
        expected = EXPECTED
    else:
        wires = (read_limited(args.packet, MAX_PACKET),)
        expected = ("REPLAY",)
    statuses = []
    versions = set()
    for packet, status in zip(wires, expected, strict=True):
        with socket.create_connection((server_ip, port), timeout=3, source_address=(client_ip, 0)) as raw:
            with context.wrap_socket(raw, server_hostname=server_ip) as conn:
                conn.sendall(frame(packet))
                response = json.loads(read_frame(conn, time.monotonic() + 3), object_pairs_hook=auth.unique_pairs)
                expected_decisions = [1 <= capacity for capacity in mesh.CAPACITIES] if status == "ADMITTED" else []
                if response != {"status": status, "decisions": expected_decisions}:
                    raise ValueError("unexpected qualification response")
                statuses.append(status)
                versions.add(conn.version())
    print(
        json.dumps(
            {
                "role": args.mode,
                "statuses": statuses,
                "tls": sorted(versions),
                "production_qualified": False,
                "independent_host_attestation": False,
            },
            sort_keys=True,
        )
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("init", "serve", "probe", "serve-replay", "replay"))
    for name in ("root", "config", "credentials", "store", "packet"):
        parser.add_argument("--" + name, required=True, type=Path)
    args = parser.parse_args()
    # Both peers must use locally provisioned, clean, pinned source. No network fetches.
    if (args.root / "orqevia").resolve() != Path(__file__).resolve().parents[1]:
        raise ValueError("workspace must reference the executing ORQEVIA checkout")
    check_revision(args.root / "auth-source", "2e39db932b12b2788c18a00b2656e77aee5cd831")
    check_revision(args.root / "peer-the-portal", PORTAL_REVISION)
    admission, auth, mesh = modules(args.root)
    config = provision(args, admission, auth)
    if args.mode == "init":
        admission.baseline.initialize(args.store)
    elif args.mode in ("serve", "serve-replay"):
        serve(args, admission, auth, mesh, config)
    else:
        probe(args, auth, mesh, config)


if __name__ == "__main__":
    main()
