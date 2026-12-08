"""Isolated staging records; actual routers and SQLite, no network delivery."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import integration_records, portal_api, velyqua_api


class TenantRecordTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.tenant_root = root / "tenants"
        self.tenant_root.mkdir(mode=0o700)
        self.tenants = [uuid4(), uuid4()]
        for tenant in self.tenants:
            (self.tenant_root / f"{tenant}.sqlite3").touch(mode=0o600)
        self.legacy_root = root / "legacy"
        self.identities = [uuid4() for _ in range(5)]
        self.tokens = [secrets.token_urlsafe(32) for _ in self.identities]
        records = [
            {
                "client_id": str(identity),
                "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                "scopes": ["portal", "evidence"] if index == 4 else ["portal" if index % 2 == 0 else "evidence"],
            }
            for index, (identity, token) in enumerate(zip(self.identities, self.tokens))
        ]
        bindings = {str(identity): str(self.tenants[index // 2]) for index, identity in enumerate(self.identities[:4])}
        for context in (
            patch.object(integration_records, "_TENANT_ROOT", self.tenant_root),
            patch.dict(
                os.environ,
                {
                    "ORQEVIA_DATA_DIR": str(self.legacy_root),
                    "ORQEVIA_INTEGRATION_AUTH_MODE": "scoped",
                    "ORQEVIA_INTEGRATION_TOKEN": "",
                    "ORQEVIA_INTEGRATION_CLIENTS_JSON": json.dumps(records),
                    "ORQEVIA_INTEGRATION_QUOTA_MODE": "off",
                    "ORQEVIA_INTEGRATION_RECORD_MODE": "tenant-staging",
                    "ORQEVIA_INTEGRATION_TENANT_BINDINGS_JSON": json.dumps(bindings),
                },
            ),
        ):
            context.start()
            self.addCleanup(context.stop)
        app = FastAPI()
        app.include_router(portal_api.router)
        app.include_router(velyqua_api.router)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def headers(self, index):
        return {"Authorization": "Bearer " + self.tokens[index], "X-Tenant-ID": str(self.tenants[0])}

    def candidate(self, title, candidate_id="PTL-EXP-TENANT-001"):
        return {
            "candidate": {
                "schema_version": "1.0",
                "candidate_id": candidate_id,
                "source": "the-portal",
                "title": title,
                "question": "Can observations improve early warning?",
                "hypothesis": "A synthetic fixture",
                "node_ids": ["PTL-A"],
                "concepts": ["sensor"],
                "provenance": ["fixture"],
                "evidence_boundary": "Synthetic only.",
                "status": "proposed",
            }
        }

    def event(self, spec, account):
        return {
            "event": {
                "schema_version": "1.0",
                "operation_id": "op-tenant-fixture",
                "account_id": str(account),
                "aggregate_type": "experiment_execution",
                "aggregate_id": spec["experiment_id"],
                "event_type": "experiment_execution.awaiting_owner_approval",
                "payload": {
                    "experiment_id": spec["experiment_id"],
                    "candidate_id": spec["candidate_id"],
                    "state": "awaiting_owner_approval",
                    "objective": spec["objective"],
                    "evidence_requirements": spec["evidence_requirements"],
                    "owner_approval": None,
                    "created_at": spec["created_at"],
                },
                "occurred_at": spec["created_at"],
            }
        }

    def test_actual_routers_isolate_records_and_bind_evidence_accounts(self):
        portal = "/api/integrations/portal/experiments"
        events = "/api/integrations/velyqua/events"
        one = self.client.post(portal, json=self.candidate("Tenant A"), headers=self.headers(0))
        self.assertEqual(one.status_code, 200, one.text)
        spec = one.json()["experiment_spec"]
        self.assertEqual(self.client.get(portal, headers=self.headers(2)).json(), {"experiments": []})
        self.assertEqual(self.client.get(portal + "/PTL-EXP-TENANT-001", headers=self.headers(2)).status_code, 404)
        self.assertEqual(self.client.get(portal, headers=self.headers(4)).status_code, 403)
        self.assertEqual(
            self.client.post(events, json=self.event(spec, self.tenants[0]), headers=self.headers(3)).status_code, 403
        )
        self.assertEqual(
            self.client.post(events, json=self.event(spec, self.tenants[1]), headers=self.headers(3)).status_code, 409
        )

        with patch.object(velyqua_api, "deliver_pending_portal_results") as delivery:
            accepted = self.client.post(events, json=self.event(spec, self.tenants[0]), headers=self.headers(1))
            self.assertEqual(accepted.status_code, 200, accepted.text)
            self.assertEqual(accepted.json()["portal_delivery"]["status"], "tenant_delivery_disabled")
            evaluation = "/api/integrations/velyqua/evaluations/" + spec["experiment_id"]
            self.assertEqual(self.client.get(evaluation, headers=self.headers(1)).status_code, 200)
            self.assertEqual(self.client.get(evaluation, headers=self.headers(3)).status_code, 404)
            self.assertEqual(
                self.client.post("/api/integrations/portal/results/flush", headers=self.headers(1)).status_code, 403
            )
            delivery.assert_not_called()

        two = self.client.post(portal, json=self.candidate("Tenant B"), headers=self.headers(2))
        self.assertEqual(two.status_code, 200, two.text)
        self.assertFalse(two.json()["idempotent"])
        for index, title in ((0, "Tenant A"), (2, "Tenant B")):
            result = self.client.get(portal + "/PTL-EXP-TENANT-001", headers=self.headers(index))
            self.assertEqual(result.json()["candidate"]["title"], title)
        self.assertFalse(self.legacy_root.exists())

    def test_invalid_binding_or_unsafe_store_fails_closed(self):
        portal = "/api/integrations/portal/experiments"
        with patch.dict(os.environ, {"ORQEVIA_INTEGRATION_TENANT_BINDINGS_JSON": "not-json"}):
            self.assertEqual(self.client.get(portal, headers=self.headers(0)).status_code, 503)
        path = self.tenant_root / f"{self.tenants[0]}.sqlite3"
        path.chmod(0o644)
        self.assertEqual(self.client.get(portal, headers=self.headers(0)).status_code, 503)
        path.unlink()
        path.symlink_to(self.tenant_root / f"{self.tenants[1]}.sqlite3")
        self.assertEqual(self.client.get(portal, headers=self.headers(0)).status_code, 503)
        self.assertFalse(self.legacy_root.exists())
