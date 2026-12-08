"""File-backed credential lifecycle, qualified with synthetic identities only."""

import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import integration_auth, integration_quota, velyqua_api


class CredentialLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.identity = str(uuid4())
        self.old, self.new = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.clock = 1800000000
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "clients.json"
        for context in (
            patch.object(integration_auth, "_CLIENT_FILE", str(self.path)),
            patch.object(integration_auth.time, "time", side_effect=lambda: self.clock),
            patch.dict(
                os.environ,
                {
                    "ORQEVIA_INTEGRATION_AUTH_MODE": "scoped-file",
                    "ORQEVIA_INTEGRATION_TOKEN": "",
                    "ORQEVIA_INTEGRATION_CLIENTS_JSON": "",
                    "ORQEVIA_INTEGRATION_QUOTA_MODE": "local-staging",
                },
            ),
        ):
            context.start()
            self.addCleanup(context.stop)
        self.clients = []
        for _ in range(2):
            app = FastAPI()
            app.include_router(velyqua_api.router)

            @app.get("/fixture/identity")
            def identity(principal=Depends(integration_auth.require_evidence_client)):
                return {"client_id": str(principal.client_id)}

            client = TestClient(app)
            self.clients.append(client)
            self.addCleanup(client.close)

    def credential(self, token, *, lower=None, upper=None, revoked=False):
        return {
            "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
            "not_before": self.clock - 60 if lower is None else lower,
            "expires_at": self.clock + 3600 if upper is None else upper,
            "revoked": revoked,
        }

    def record(self, credentials, identity=None):
        return {"client_id": identity or self.identity, "scopes": ["evidence"], "credentials": credentials}

    def write(self, records):
        temporary = self.path.with_suffix(".new")
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            json.dump(records, stream)
        os.replace(temporary, self.path)

    def get(self, token, index=0):
        return self.clients[index].get("/fixture/identity", headers={"Authorization": "Bearer " + token})

    def test_rotation_overlap_revocation_and_stable_quota_identity(self):
        old = self.credential(self.old)
        new = self.credential(self.new)
        self.write([self.record([old])])
        self.assertEqual(self.get(self.old).json(), {"client_id": self.identity})
        self.assertEqual(self.get(self.new).status_code, 401)
        self.write([self.record([old, new])])
        admitted = []

        def admit(principal):
            admitted.append(str(principal.client_id))
            return True, 0

        with (
            patch.object(integration_quota, "_admit", side_effect=admit),
            patch.object(velyqua_api, "deliver_pending_portal_results", return_value={"status": "fixture"}) as delivery,
        ):
            path = "/api/integrations/portal/results/flush"
            for index, token in enumerate((self.old, self.new)):
                response = self.clients[index].post(path, headers={"Authorization": "Bearer " + token})
                self.assertEqual(response.status_code, 200)
            self.assertEqual(admitted, [self.identity, self.identity])
            self.write([self.record([{**old, "revoked": True}, new])])
            for index in range(2):
                self.assertEqual(self.get(self.old, index).status_code, 401)
                self.assertEqual(self.get(self.new, index).json(), {"client_id": self.identity})
            self.assertEqual(
                self.clients[0].post(path, headers={"Authorization": "Bearer " + self.old}).status_code, 401
            )
            self.assertEqual(delivery.call_count, 2)
            self.assertEqual(len(admitted), 2)

    def test_validity_boundaries_and_removal(self):
        self.write([self.record([self.credential(self.new, lower=self.clock + 10, upper=self.clock + 20)])])
        self.assertEqual(self.get(self.new).status_code, 401)
        self.clock += 10
        self.assertEqual(self.get(self.new).status_code, 200)
        self.clock += 10
        self.assertEqual(self.get(self.new).status_code, 401)
        self.write([self.record([self.credential(self.old)])])
        self.assertEqual(self.get(self.new).status_code, 401)
        self.assertEqual(self.get(self.old).status_code, 200)

    def test_file_and_configuration_fail_closed(self):
        self.assertEqual(self.get(self.old).status_code, 503)
        self.write([self.record([self.credential(self.old)])])
        self.assertEqual(self.get(self.old).status_code, 200)
        self.path.chmod(0o644)
        self.assertEqual(self.get(self.old).status_code, 503)
        self.path.unlink()
        target = self.path.with_name("target")
        target.write_text("[]")
        target.chmod(0o600)
        self.path.symlink_to(target)
        self.assertEqual(self.get(self.old).status_code, 503)
        self.path.unlink()
        self.write([self.record([self.credential(self.old)]), self.record([self.credential(self.old)], str(uuid4()))])
        self.assertEqual(self.get(self.old).status_code, 503)
        self.write([self.record([self.credential(self.old, upper=self.clock + 91 * 86400)])])
        self.assertEqual(self.get(self.old).status_code, 503)
        self.write([self.record([self.credential(self.old)])])
        with patch.dict(os.environ, {"ORQEVIA_INTEGRATION_CLIENTS_JSON": "[]"}):
            self.assertEqual(self.get(self.old).status_code, 503)
        self.path.unlink()
        self.assertEqual(self.get(self.old).status_code, 503)
