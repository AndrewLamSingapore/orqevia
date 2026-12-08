"""Actual isolated entrypoint with synthetic identity, database and network denial."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app import independent_execution_entry, integration_records
from app.evidence_product import validate_receipt


@unittest.skipUnless(os.environ.get("ORQEVIA_EXECUTION_CI") == "1", "disposable database only")
class IndependentExecutionTests(unittest.TestCase):
    def test_independent_execution_with_durable_admission(self):
        import psycopg
        from psycopg import sql

        def admin():
            return psycopg.connect(
                host="127.0.0.1",
                port=55432,
                dbname="orqevia_integration_quota",
                user="oq_quota_ci_admin",
                password=os.environ["ORQEVIA_INTEGRATION_QUOTA_CI_ADMIN_PASSWORD"],
            )

        with admin() as conn:
            conn.execute(Path("deploy/staging/integration-quota.sql").read_text())
            conn.execute(
                sql.SQL(
                    "CREATE ROLE oq_integration_quota_runtime LOGIN PASSWORD {} NOSUPERUSER "
                    "NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS"
                ).format(sql.Literal(os.environ["ORQEVIA_INTEGRATION_QUOTA_PASSWORD"]))
            )
            conn.execute("GRANT USAGE ON SCHEMA orqevia_integration_quota TO oq_integration_quota_runtime")
            conn.execute(
                "GRANT EXECUTE ON FUNCTION orqevia_integration_quota.admit(uuid) TO oq_integration_quota_runtime"
            )

        ids = [uuid4() for _ in range(3)]
        tenant = uuid4()
        tokens = [secrets.token_urlsafe(32) for _ in ids]
        records = [
            {
                "client_id": str(identity),
                "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                "scopes": ["portal"] if index == 1 else ["synthetic.execute"],
            }
            for index, (identity, token) in enumerate(zip(ids, tokens))
        ]
        path = "/v1/synthetic/batch-capacity"
        payload = {"quantity": 800, "units_per_batch": 70}
        headers = [{"Authorization": "Bearer " + token} for token in tokens]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tenant_root = root / "tenants"
            tenant_root.mkdir(mode=0o700)
            (tenant_root / f"{tenant}.sqlite3").touch(mode=0o600)
            with (
                patch.object(integration_records, "_TENANT_ROOT", tenant_root),
                patch.dict(
                    os.environ,
                    {
                        "ORQEVIA_INDEPENDENT_EXECUTION_MODE": "synthetic-staging",
                        "ORQEVIA_INTEGRATION_AUTH_MODE": "scoped",
                        "ORQEVIA_INTEGRATION_TOKEN": "",
                        "ORQEVIA_INTEGRATION_CLIENTS_JSON": json.dumps(records),
                        "ORQEVIA_INTEGRATION_RECORD_MODE": "tenant-staging",
                        "ORQEVIA_INTEGRATION_TENANT_BINDINGS_JSON": json.dumps({str(ids[0]): str(tenant)}),
                        "ORQEVIA_INTEGRATION_QUOTA_MODE": "local-staging",
                        "ORQEVIA_LOCAL_ONLY": "1",
                        "ORQEVIA_CHINA_CLOUD": "0",
                        "ORQEVIA_DATA_DIR": str(root / "owner-must-not-exist"),
                    },
                ),
                TestClient(independent_execution_entry.app) as client,
            ):
                self.assertEqual(client.post(path, json=payload).status_code, 401)
                self.assertEqual(client.post(path, json=payload, headers=headers[1]).status_code, 403)
                self.assertEqual(client.post(path, json=payload, headers=headers[2]).status_code, 403)
                for forbidden in ("/docs", "/openapi.json", "/health", "/pwa/", "/api/compute-queue/jobs"):
                    self.assertEqual(client.get(forbidden).status_code, 404)
                with patch.dict(os.environ, {"ORQEVIA_LOCAL_ONLY": "0"}):
                    self.assertEqual(client.post(path, json=payload, headers=headers[0]).status_code, 503)
                with patch.dict(os.environ, {"ORQEVIA_INTEGRATION_QUOTA_MODE": "off"}):
                    self.assertEqual(client.post(path, json=payload, headers=headers[0]).status_code, 503)
                with patch("urllib.request.urlopen", side_effect=AssertionError("external network forbidden")):
                    result = client.post(path, json=payload, headers=headers[0])
                self.assertEqual(result.status_code, 200, result.text)
                body = result.json()
                self.assertEqual(
                    body["result"], {"quantity": 800, "units_per_batch": 70, "batches": 12, "unused_capacity": 40}
                )
                self.assertEqual(body["receipt_integrity"], "VALID")
                self.assertEqual(body["verification"], "PARTIAL")
                self.assertIsNone(body["signature"])
                self.assertEqual(body["provider_calls"], 0)
                self.assertEqual(validate_receipt(body["receipt"])["verdict"], "VALID")
                for _ in range(15):
                    self.assertEqual(client.post(path, json=payload, headers=headers[0]).status_code, 200)
                denied = client.post(path, json=payload, headers=headers[0])
                self.assertEqual(denied.status_code, 429)
                self.assertTrue(1 <= int(denied.headers["Retry-After"]) <= 3600)
                self.assertFalse((root / "owner-must-not-exist").exists())
            self.assertEqual((tenant_root / f"{tenant}.sqlite3").stat().st_size, 0)

        with admin() as conn:
            counts = conn.execute("SELECT client_id, admitted FROM orqevia_integration_quota.counter").fetchall()
            self.assertEqual(counts, [(ids[0], 16)])
        print("INDEPENDENT_EXECUTION: authenticated bounded task, evidence integrity and durable quotas PASS")
