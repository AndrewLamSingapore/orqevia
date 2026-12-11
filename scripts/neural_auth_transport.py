"""Authenticated synthetic neural envelope; no production keys or network."""

import hashlib
import hmac
import json
import math
import secrets
import struct

SCHEMA = "orqevia.synthetic-auth.v1"
MODEL = "3cdabe32ad4a299ca6ef9ed6247e4384739b3035058d0354ea713586157374ca"
SCOPE = "synthetic-only"
MAX_TTL = 60
MAX_REPLAY = 1024


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


class Channel:
    """One direction, one ephemeral session; provision keys outside this module."""

    def __init__(self, key, source, target, session):
        if type(key) is not bytes or len(key) != 32:
            raise ValueError("32-byte directional key required")
        if source == target or not all(type(v) is str and 0 < len(v) <= 64 for v in (source, target, session)):
            raise ValueError("invalid channel binding")
        self.key = key
        self.binding = {"source": source, "target": target, "session": session}
        self.seen = {}
        self.last_time = -1

    def sign(self, activation, now, ttl=30):
        if type(now) is not int or now < 0 or type(ttl) is not int or not 1 <= ttl <= MAX_TTL:
            raise ValueError("invalid time")
        self.validate_payload(activation)
        body = {
            **self.binding,
            "schema": SCHEMA,
            "scope": SCOPE,
            "model": MODEL,
            "dtype": "float32-le",
            "shape": [2],
            "issued": now,
            "expires": now + ttl,
            "nonce": secrets.token_hex(16),
            "activation": activation,
        }
        return canonical({"body": body, "mac": hmac.new(self.key, canonical(body), hashlib.sha256).hexdigest()})

    @staticmethod
    def validate_payload(value):
        if type(value) is not str or len(value) != 16:
            raise ValueError("invalid payload length")
        raw = bytes.fromhex(value)
        if raw.hex() != value:
            raise ValueError("noncanonical payload")
        if not all(math.isfinite(x) and abs(x) <= 1 for x in struct.unpack("<2f", raw)):
            raise ValueError("invalid activation")

    def verify(self, packet, now):
        if type(now) is not int or now < self.last_time or now < 0:
            raise ValueError("invalid receiver clock")
        if type(packet) is not bytes or len(packet) > 2048:
            raise ValueError("invalid packet size")
        obj = json.loads(packet, object_pairs_hook=unique_pairs)
        if type(obj) is not dict or set(obj) != {"body", "mac"}:
            raise ValueError("invalid envelope")
        body, mac = obj["body"], obj["mac"]
        if type(body) is not dict or type(mac) is not str or len(mac) != 64:
            raise ValueError("invalid authentication fields")
        expected = hmac.new(self.key, canonical(body), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac.encode("utf-8"), expected.encode("ascii")):
            raise ValueError("authentication failed")
        fixed = {**self.binding, "schema": SCHEMA, "scope": SCOPE, "model": MODEL, "dtype": "float32-le", "shape": [2]}
        if set(body) != set(fixed) | {"issued", "expires", "nonce", "activation"}:
            raise ValueError("invalid schema")
        if any(body[k] != v for k, v in fixed.items()):
            raise ValueError("binding mismatch")
        issued, expires = body["issued"], body["expires"]
        if type(issued) is not int or type(expires) is not int:
            raise ValueError("invalid time fields")
        if not 1 <= expires - issued <= MAX_TTL or not issued <= now < expires:
            raise ValueError("expired or future message")
        nonce = body["nonce"]
        if type(nonce) is not str or len(nonce) != 32 or bytes.fromhex(nonce).hex() != nonce:
            raise ValueError("invalid nonce")
        self.validate_payload(body["activation"])
        self.last_time = now
        self.seen = {n: e for n, e in self.seen.items() if e > now}
        if nonce in self.seen or len(self.seen) >= MAX_REPLAY:
            raise ValueError("replay or capacity exceeded")
        self.seen[nonce] = expires
        return {
            "schema": "orqevia.synthetic-latent.v1",
            "model": MODEL,
            "source": body["source"],
            "target": body["target"],
            "activation": body["activation"],
        }


def main():
    key = secrets.token_bytes(32)
    sender = Channel(key, "the-portal", "orqevia", "fictional-session")
    receiver = Channel(key, "the-portal", "orqevia", "fictional-session")
    packet = sender.sign(struct.pack("<2f", 0.25, -0.5).hex(), 100)
    assert receiver.verify(packet, 100)["activation"] == "0000803e000000bf"
    rejected = 0
    changed = json.loads(packet)
    changed["body"]["activation"] = "0000000000000000"
    cases = [
        (receiver, packet, 100),
        (receiver, canonical(changed), 100),
        (Channel(secrets.token_bytes(32), "the-portal", "orqevia", "fictional-session"), packet, 100),
        (Channel(key, "the-portal", "velyqua", "fictional-session"), packet, 100),
        (Channel(key, "the-portal", "orqevia", "different-session"), packet, 100),
        (Channel(key, "the-portal", "orqevia", "fictional-session"), packet, 130),
        (Channel(key, "the-portal", "orqevia", "fictional-session"), packet, 99),
        (receiver, b"x" * 2049, 100),
        (receiver, b'{"body":{},"body":{},"mac":"x"}', 100),
    ]
    for channel, wire, now in cases:
        try:
            channel.verify(wire, now)
        except ValueError:
            rejected += 1
        else:
            raise AssertionError("invalid packet accepted")
    print(
        json.dumps(
            {
                "valid": 1,
                "rejected": rejected,
                "production_qualified": False,
                "scope": "single-process ephemeral HMAC authentication, no TLS or key distribution",
            }
        )
    )


if __name__ == "__main__":
    main()
