"""Offline durable replay-admission experiment; no auth or production integration."""

import hashlib
import json
import multiprocessing
import re
import sqlite3
import tempfile
from pathlib import Path

MAX_PAYLOAD = 65536
MAX_LIFETIME = 300
MAX_RECEIPTS = 4096
IDENTIFIER = re.compile(r"[A-Za-z0-9_-]{1,64}")
DIGEST = re.compile(r"[0-9a-f]{64}")
NONCE = re.compile(r"[0-9a-f]{32}")
FIELDS = {
    "issuer",
    "recipient",
    "session",
    "grant_id",
    "nonce",
    "scope",
    "model_revision",
    "codec",
    "payload_sha256",
    "issued_at",
    "expires_at",
}


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def initialize(path):
    """Explicitly provision a disposable database; admission never creates it."""
    path = Path(path)
    if path.exists():
        raise ValueError("already provisioned")
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE admissions (issuer TEXT NOT NULL, nonce TEXT NOT NULL, "
            "binding TEXT NOT NULL, admitted_at INTEGER NOT NULL, PRIMARY KEY (issuer, nonce))"
        )
        conn.execute("CREATE TABLE clock_floor (id INTEGER PRIMARY KEY CHECK(id=1), value INTEGER NOT NULL)")
        conn.execute("INSERT INTO clock_floor VALUES (1, 0)")


def admit(path, metadata, payload, trusted_grant, now):
    """Caller must supply authenticated metadata and independently trusted grant.

    Returns a local admission status only. Does not verify signatures or run effects.
    No receipt pruning; capacity exhaustion fails closed.
    """
    if not isinstance(metadata, dict) or set(metadata) != FIELDS:
        return "INVALID_SCHEMA"
    if type(payload) is not bytes or not 1 <= len(payload) <= MAX_PAYLOAD:
        return "INVALID_PAYLOAD"
    for field in ("issuer", "recipient", "session", "grant_id", "scope", "codec"):
        if not isinstance(metadata[field], str) or not IDENTIFIER.fullmatch(metadata[field]):
            return "INVALID_SCHEMA"
    for field, pattern in (("nonce", NONCE), ("model_revision", DIGEST), ("payload_sha256", DIGEST)):
        if not isinstance(metadata[field], str) or not pattern.fullmatch(metadata[field]):
            return "INVALID_SCHEMA"
    if any(type(value) is not int for value in (now, metadata["issued_at"], metadata["expires_at"])):
        return "INVALID_TIME"
    issued, expires = metadata["issued_at"], metadata["expires_at"]
    if not 0 <= issued <= now < expires <= issued + MAX_LIFETIME or expires > 2**63 - 1:
        return "INVALID_TIME"
    if metadata["payload_sha256"] != digest(payload):
        return "INVALID_PAYLOAD"
    # Grant is external policy, not supplied by an untrusted packet. Deny by default.
    if not isinstance(trusted_grant, dict) or trusted_grant.get("enabled") is not True:
        return "DENIED"
    if any(
        trusted_grant.get(k) != metadata[k]
        for k in ("issuer", "recipient", "session", "grant_id", "scope", "model_revision", "codec")
    ):
        return "DENIED"
    grant_expiry = trusted_grant.get("expires_at")
    if type(grant_expiry) is not int or expires > grant_expiry:
        return "DENIED"
    if metadata["scope"] != "synthetic-read-only" or metadata["codec"] not in (
        "hard-u8",
        "posterior-u8",
        "float32-pair-le",
    ):
        return "DENIED"
    if metadata["codec"] == "float32-pair-le" and len(payload) != 8:
        return "INVALID_PAYLOAD"
    binding = digest(json.dumps(metadata, sort_keys=True, separators=(",", ":")).encode("ascii"))
    conn = None
    try:
        uri = Path(path).resolve().as_uri() + "?mode=rw"
        conn = sqlite3.connect(uri, uri=True, timeout=5, isolation_level=None)
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("BEGIN IMMEDIATE")
        floor = conn.execute("SELECT value FROM clock_floor WHERE id=1").fetchone()
        if floor is None or now < floor[0]:
            return "CLOCK_ROLLBACK"
        conn.execute("UPDATE clock_floor SET value=? WHERE id=1", (now,))
        old = conn.execute(
            "SELECT binding FROM admissions WHERE issuer=? AND nonce=?",
            (metadata["issuer"], metadata["nonce"]),
        ).fetchone()
        if old is not None:
            conn.commit()
            return "REPLAY" if old[0] == binding else "NONCE_CONFLICT"
        count = conn.execute("SELECT count(*) FROM admissions").fetchone()[0]
        if count >= MAX_RECEIPTS:
            conn.commit()
            return "CAPACITY"
        conn.execute(
            "INSERT INTO admissions VALUES (?, ?, ?, ?)",
            (metadata["issuer"], metadata["nonce"], binding, now),
        )
        conn.commit()
        return "ADMITTED"
    except (sqlite3.Error, OSError, ValueError, OverflowError):
        return "STORE_UNAVAILABLE"
    finally:
        if conn is not None:
            conn.close()


def worker(path, metadata, payload, grant, now, start, output):
    start.wait(10)
    output.put(admit(path, metadata, payload, grant, now))


def run():
    # Fictional values only. No real keys, tokens, external service or model weights.
    now = 1800000000
    payload = bytes([1, 2])
    grant = {
        "enabled": True,
        "issuer": "synthetic-sender",
        "recipient": "synthetic-receiver",
        "session": "synthetic-session",
        "grant_id": "synthetic-grant",
        "scope": "synthetic-read-only",
        "model_revision": "a" * 64,
        "codec": "hard-u8",
        "expires_at": now + 120,
    }
    metadata = {k: v for k, v in grant.items() if k not in ("enabled", "expires_at")}
    metadata.update(nonce="0" * 32, payload_sha256=digest(payload), issued_at=now - 1, expires_at=now + 60)
    tests = {}

    def check(name, actual, expected):
        tests[name] = {"actual": actual, "expected": expected, "passed": actual == expected}

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "replay.sqlite"
        check("missing_store", admit(path, metadata, payload, grant, now), "STORE_UNAVAILABLE")
        check("missing_store_not_created", path.exists(), False)
        initialize(path)
        check("first_admission", admit(path, metadata, payload, grant, now), "ADMITTED")
        check("reopened_store_replay", admit(path, metadata, payload, grant, now), "REPLAY")
        changed_payload = bytes([3, 4])
        changed = dict(metadata, payload_sha256=digest(changed_payload))
        check("nonce_conflict", admit(path, changed, changed_payload, grant, now), "NONCE_CONFLICT")
        check("tampered_payload", admit(path, metadata, changed_payload, grant, now), "INVALID_PAYLOAD")
        check("unknown_field", admit(path, dict(metadata, extra=1), payload, grant, now), "INVALID_SCHEMA")
        check("expired", admit(path, metadata, payload, grant, now + 60), "INVALID_TIME")
        check("future", admit(path, dict(metadata, issued_at=now + 1), payload, grant, now), "INVALID_TIME")
        check("revoked_grant", admit(path, metadata, payload, dict(grant, enabled=False), now), "DENIED")
        check("wrong_recipient", admit(path, dict(metadata, recipient="other"), payload, grant, now), "DENIED")
        check("wrong_session", admit(path, dict(metadata, session="other"), payload, grant, now), "DENIED")
        check(
            "cross_session_nonce_conflict",
            admit(path, dict(metadata, session="other"), payload, dict(grant, session="other"), now),
            "NONCE_CONFLICT",
        )
        check("wrong_revision", admit(path, dict(metadata, model_revision="b" * 64), payload, grant, now), "DENIED")
        check("wrong_codec", admit(path, dict(metadata, codec="posterior-u8"), payload, grant, now), "DENIED")
        check("wrong_scope", admit(path, dict(metadata, scope="production"), payload, grant, now), "DENIED")
        check("oversize", admit(path, metadata, b"x" * (MAX_PAYLOAD + 1), grant, now), "INVALID_PAYLOAD")
        check("clock_rollback", admit(path, metadata, payload, grant, now - 1), "CLOCK_ROLLBACK")
        race = dict(metadata, nonce="1" * 32)
        ctx = multiprocessing.get_context("spawn")
        start, output = ctx.Event(), ctx.Queue()
        processes = [
            ctx.Process(target=worker, args=(path, race, payload, grant, now, start, output)) for _ in range(4)
        ]
        for process in processes:
            process.start()
        start.set()
        try:
            observed = sorted(output.get(timeout=15) for _ in processes)
            check("four_process_atomic_admission", observed, ["ADMITTED", "REPLAY", "REPLAY", "REPLAY"])
        finally:
            for process in processes:
                process.join(5)
                if process.is_alive():
                    process.terminate()
                    process.join()
        check("process_restart_replay", admit(path, race, payload, grant, now), "REPLAY")
        # Test capacity without performing thousands of actual admissions.
        with sqlite3.connect(path) as conn:
            conn.executemany(
                "INSERT INTO admissions VALUES (?, ?, ?, ?)",
                (("synthetic-fill", f"{i:032x}", "test-fixture", now) for i in range(MAX_RECEIPTS - 2)),
            )
        check("capacity_fails_closed", admit(path, dict(metadata, nonce="2" * 32), payload, grant, now), "CAPACITY")
        check("existing_replay_at_capacity", admit(path, race, payload, grant, now), "REPLAY")
        corrupt = Path(directory) / "invalid.sqlite"
        corrupt.write_bytes(b"invalid database")
        check("corrupt_store", admit(corrupt, metadata, payload, grant, now), "STORE_UNAVAILABLE")
    passed = all(item["passed"] for item in tests.values())
    print(
        json.dumps(
            {
                "scope": "offline synthetic SQLite replay admission; authenticated caller assumed, not implemented",
                "all_replay_gates": passed,
                "production_qualified": False,
                "tests": tests,
            },
            sort_keys=True,
        )
    )
    if not passed:
        raise SystemExit(1)


if __name__ == "__main__":
    run()
