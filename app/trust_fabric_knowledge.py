"""Synthetic knowledge ingress using the existing Trust Fabric v1 receipt.

No execution authority, live transport, policy provisioning or knowledge-store writes.
The caller owns the SQLite database and trusted policy snapshots.
"""

import hashlib
import json
import sqlite3

from app.trust_fabric_v1 import PRODUCTS, canonical, hex_value, verify_wire

REQUEST_DOMAIN = "orqevia.trust-fabric.knowledge-request.v1"
RECIPIENT = "orqevia"
MAX_ADMISSIONS = 10000


def request_bytes(source, nonce):
    if not isinstance(source, str) or source not in PRODUCTS or not hex_value(nonce, 64):
        raise ValueError("invalid synthetic knowledge request")
    return canonical([REQUEST_DOMAIN, source, RECIPIENT, nonce])


def initialize_ledger(connection):
    """Explicit fixture schema initialization; caller supplies a dedicated database."""
    if connection.in_transaction:
        raise ValueError("dedicated idle ledger connection required")
    connection.execute(
        "CREATE TABLE IF NOT EXISTS synthetic_knowledge_admissions ("
        "source TEXT NOT NULL, recipient TEXT NOT NULL, nonce TEXT NOT NULL, "
        "PRIMARY KEY (source, recipient, nonce)) WITHOUT ROWID"
    )
    connection.commit()


def admit(wire, artifact, request, pins, grants, now, connection):
    """Record at most one synthetic admission per source/recipient/nonce.

    ACCEPTED means a signed synthetic artifact passed policy and replay checks,
    not that its content is true or any external action is authorized.
    """
    if not isinstance(request, bytes) or not 1 <= len(request) <= 512:
        return "INVALID"
    try:
        fields = json.loads(request.decode("ascii"))
        if not isinstance(fields, list) or len(fields) != 4:
            return "INVALID"
        domain, source, recipient, nonce = fields
        if domain != REQUEST_DOMAIN or recipient != RECIPIENT:
            return "INVALID"
        if request != request_bytes(source, nonce):
            return "INVALID"
    except (ValueError, TypeError, RecursionError):
        return "INVALID"
    verdict = verify_wire(wire, artifact, pins, grants, now)
    if verdict != "VALID":
        return verdict
    receipt = json.loads(wire.decode("ascii"))["fields"]
    if receipt[1] != source or receipt[11] != hashlib.sha256(request).hexdigest():
        return "INVALID"
    if not isinstance(connection, sqlite3.Connection):
        return "LEDGER_UNAVAILABLE"
    started = False
    try:
        if connection.in_transaction:
            return "LEDGER_UNAVAILABLE"
        connection.execute("BEGIN IMMEDIATE")
        started = True
        exists = connection.execute(
            "SELECT 1 FROM synthetic_knowledge_admissions "
            "WHERE source=? AND recipient=? AND nonce=?", (source, recipient, nonce)
        ).fetchone()
        if exists:
            connection.rollback()
            return "REPLAY"
        count = connection.execute("SELECT COUNT(*) FROM synthetic_knowledge_admissions").fetchone()[0]
        if count >= MAX_ADMISSIONS:
            connection.rollback()
            return "LEDGER_FULL"
        connection.execute(
            "INSERT INTO synthetic_knowledge_admissions VALUES (?, ?, ?)",
            (source, recipient, nonce),
        )
        connection.commit()
        return "ACCEPTED"
    except sqlite3.Error:
        if started:
            try:
                connection.rollback()
            except sqlite3.Error:
                pass
        return "LEDGER_UNAVAILABLE"
