"""Durable tenant receipt archive using real SQLite and actual evidence SDK."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from fastapi import HTTPException

from app.gateway_receipts import read_calculation, record_calculation
from app.integration_records import TenantStore


class GatewayReceiptTests(unittest.TestCase):
    def test_replay_tenant_boundary_and_tamper_detection(self):
        with tempfile.TemporaryDirectory() as root:
            stores = [TenantStore(uuid4(), Path(root) / f"{index}.sqlite3") for index in range(2)]
            for store in stores:
                store.path.touch(mode=0o600)
            request = uuid4()
            with ThreadPoolExecutor(max_workers=4) as pool:
                outcomes = list(pool.map(lambda _: record_calculation(stores[0], request, 800, 70), range(8)))
            self.assertEqual(sum(not replay for _, replay in outcomes), 1)
            original = outcomes[0][0]
            self.assertTrue(all(record == original for record, _ in outcomes))
            self.assertEqual(original["result"]["batches"], 12)
            self.assertEqual(read_calculation(stores[0], request), original)
            with self.assertRaises(HTTPException) as missing:
                read_calculation(stores[1], request)
            self.assertEqual(missing.exception.status_code, 404)
            with self.assertRaises(HTTPException) as conflict:
                record_calculation(stores[0], request, 900, 70)
            self.assertEqual(conflict.exception.status_code, 409)
            other, replay = record_calculation(stores[1], request, 900, 70)
            self.assertFalse(replay)
            self.assertEqual(other["result"]["batches"], 13)
            with sqlite3.connect(stores[0].path) as db:
                db.execute("UPDATE gateway_calculation_receipts SET record_digest='invalid'")
            with self.assertRaises(HTTPException) as tampered:
                read_calculation(stores[0], request)
            self.assertEqual(tampered.exception.status_code, 503)
            self.assertEqual(read_calculation(stores[1], request), other)


    def test_valid_receipt_cannot_be_transplanted_to_another_request(self):
        with tempfile.TemporaryDirectory() as root:
            store = TenantStore(uuid4(), Path(root) / "tenant.sqlite3")
            store.path.touch(mode=0o600)
            first_id, second_id = uuid4(), uuid4()
            first, _ = record_calculation(store, first_id, 800, 70)
            second, _ = record_calculation(store, second_id, 800, 70)
            self.assertNotEqual(first["request_id"], second["request_id"])
            self.assertEqual(first["inputs"], second["inputs"])
            with sqlite3.connect(store.path) as db:
                original = db.execute(
                    "SELECT record_json, record_digest FROM gateway_calculation_receipts WHERE request_id=?",
                    (str(second_id),),
                ).fetchone()
                transplant = db.execute(
                    "SELECT record_json, record_digest FROM gateway_calculation_receipts WHERE request_id=?",
                    (str(first_id),),
                ).fetchone()
                db.execute(
                    "UPDATE gateway_calculation_receipts SET record_json=?, record_digest=? WHERE request_id=?",
                    (*transplant, str(second_id)),
                )
            # Both the transplanted record digest and its embedded receipt
            # remain valid; it is the request identity binding that is wrong.
            for operation in (
                lambda: read_calculation(store, second_id),
                lambda: record_calculation(store, second_id, 800, 70),
            ):
                with self.assertRaises(HTTPException) as rejected:
                    operation()
                self.assertEqual(rejected.exception.status_code, 503)
            self.assertEqual(read_calculation(store, first_id), first)
            with sqlite3.connect(store.path) as db:
                unchanged = db.execute(
                    "SELECT record_json, record_digest FROM gateway_calculation_receipts WHERE request_id=?",
                    (str(second_id),),
                ).fetchone()
                self.assertEqual(unchanged, transplant)
                db.execute(
                    "UPDATE gateway_calculation_receipts SET record_json=?, record_digest=? WHERE request_id=?",
                    (*original, str(second_id)),
                )
            self.assertEqual(read_calculation(store, second_id), second)
            self.assertEqual(record_calculation(store, second_id, 800, 70), (second, True))
