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
