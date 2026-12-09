"""Tenant-local durable synthetic receipt archive; no owner data or provider calls."""

from contextlib import closing
import hashlib
import json
import sqlite3
from uuid import UUID

from fastapi import HTTPException

from app.evidence_product import validate_receipt
from app.integration_records import TenantStore, connect_records
from scripts.public_execution_lab import execute


def _unavailable():
    return HTTPException(503, "gateway execution record unavailable")


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _schema(connection):
    connection.execute(
        """CREATE TABLE IF NOT EXISTS gateway_calculation_receipts (
            request_id TEXT PRIMARY KEY,
            input_digest TEXT NOT NULL,
            record_json TEXT NOT NULL,
            record_digest TEXT NOT NULL
        )"""
    )


def _validate(row):
    try:
        encoded = row["record_json"]
        if hashlib.sha256(encoded.encode()).hexdigest() != row["record_digest"]:
            raise ValueError("record digest mismatch")
        record = json.loads(encoded)
        if record["request_id"] != row["request_id"]:
            raise ValueError("request identifier binding mismatch")
        if validate_receipt(record["receipt"])["verdict"] != "VALID":
            raise ValueError("receipt integrity mismatch")
        if record["receipt"]["envelope"]["observations"][0]["value"] != record["result"]:
            raise ValueError("result binding mismatch")
        if hashlib.sha256(_encode(record["inputs"]).encode()).hexdigest() != row["input_digest"]:
            raise ValueError("input binding mismatch")
        return record
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise _unavailable() from None


def read_calculation(store: TenantStore, request_id: UUID):
    try:
        with closing(connect_records(store)) as connection, connection:
            _schema(connection)
            row = connection.execute(
                "SELECT * FROM gateway_calculation_receipts WHERE request_id=?", (str(request_id),)
            ).fetchone()
            if row is None:
                raise HTTPException(404, "gateway execution record not found")
            return _validate(row)
    except sqlite3.Error:
        raise _unavailable() from None


def record_calculation(store: TenantStore, request_id: UUID, quantity: int, units: int):
    inputs = {"quantity": quantity, "units_per_batch": units}
    digest = hashlib.sha256(_encode(inputs).encode()).hexdigest()
    try:
        with closing(connect_records(store)) as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            _schema(connection)
            row = connection.execute(
                "SELECT * FROM gateway_calculation_receipts WHERE request_id=?", (str(request_id),)
            ).fetchone()
            if row is not None:
                if row["input_digest"] != digest:
                    raise HTTPException(409, "execution identifier already bound")
                return _validate(row), True
            outcome = execute(str(quantity), str(units))
            record = {
                "request_id": str(request_id),
                "inputs": inputs,
                "result": outcome["result"],
                "receipt": outcome["receipt"],
                "scope": "synthetic calculation, unsigned receipt; no external execution proof",
                "provider_called": False,
                "billable": False,
            }
            encoded = _encode(record)
            checksum = hashlib.sha256(encoded.encode()).hexdigest()
            connection.execute(
                "INSERT INTO gateway_calculation_receipts VALUES (?,?,?,?)",
                (str(request_id), digest, encoded, checksum),
            )
            row = connection.execute(
                "SELECT * FROM gateway_calculation_receipts WHERE request_id=?", (str(request_id),)
            ).fetchone()
            return _validate(row), False
    except (sqlite3.Error, ValueError, TypeError, KeyError):
        raise _unavailable() from None
