"""Synthetic service identity and scope qualification; no external calls."""

import hashlib
import json
import os
import secrets
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app import portal_api, velyqua_api
from app.integration_auth import require_portal_client


class IntegrationIdentityTests(unittest.TestCase):
    def setUp(self):
        self.portal_id, self.evidence_id = str(uuid4()), str(uuid4())
        self.portal_token, self.evidence_token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.records = [
            {
                "client_id": self.portal_id,
                "token_sha256": hashlib.sha256(self.portal_token.encode()).hexdigest(),
                "scopes": ["portal"],
            },
            {
                "client_id": self.evidence_id,
                "token_sha256": hashlib.sha256(self.evidence_token.encode()).hexdigest(),
                "scopes": ["evidence"],
            },
        ]
        env = patch.dict(
            os.environ,
            {
                "ORQEVIA_INTEGRATION_AUTH_MODE": "scoped",
                "ORQEVIA_INTEGRATION_TOKEN": "",
                "ORQEVIA_INTEGRATION_CLIENTS_JSON": json.dumps(self.records),
            },
        )
        env.start()
        self.addCleanup(env.stop)
        app = FastAPI()
        app.include_router(portal_api.router)
        app.include_router(velyqua_api.router)

        @app.get("/fixture/identity")
        def identity(principal=Depends(require_portal_client)):
            return {"client_id": str(principal.client_id) if principal.client_id else None}

        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def headers(self, token):
        return {"Authorization": "Bearer " + token}

    def test_identity_derived_from_secret_not_header(self):
        response = self.client.get(
            "/fixture/identity",
            headers={**self.headers(self.portal_token), "X-Client-ID": self.evidence_id},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"client_id": self.portal_id})
        response = self.client.get("/fixture/identity", headers=self.headers(self.evidence_token))
        self.assertEqual(response.status_code, 403)

    def test_actual_routers_enforce_service_scope_before_side_effects(self):
        with (
            patch.object(portal_api, "ensure_portal_schema") as portal_storage,
            patch.object(velyqua_api, "ensure_velyqua_schema") as evidence_storage,
            patch.object(velyqua_api, "deliver_pending_portal_results") as delivery,
        ):
            for method, path, token, payload in (
                ("GET", "/api/integrations/portal/experiments", self.evidence_token, None),
                ("POST", "/api/integrations/portal/experiments", self.evidence_token, {"candidate": {}}),
                ("GET", "/api/integrations/portal/experiments/fake", self.evidence_token, None),
                ("GET", "/api/integrations/velyqua/evaluations/fake", self.portal_token, None),
                ("POST", "/api/integrations/velyqua/events", self.portal_token, {"event": {}}),
                ("POST", "/api/integrations/portal/results/flush", self.portal_token, None),
            ):
                with self.subTest(method=method, path=path):
                    response = self.client.request(method, path, headers=self.headers(token), json=payload)
                    self.assertEqual(response.status_code, 403)
            portal_storage.assert_not_called()
            evidence_storage.assert_not_called()
            delivery.assert_not_called()

    def test_valid_evidence_scope_reaches_actual_flush(self):
        with patch.object(
            velyqua_api, "deliver_pending_portal_results", return_value={"status": "fixture"}
        ) as delivery:
            response = self.client.post(
                "/api/integrations/portal/results/flush", headers=self.headers(self.evidence_token)
            )
            self.assertEqual(response.status_code, 200)
            delivery.assert_called_once_with(limit=50)

    def test_unknown_and_duplicate_credentials_denied(self):
        for headers in (
            {},
            self.headers(secrets.token_urlsafe(32)),
            [("Authorization", "Bearer " + self.portal_token), ("Authorization", "Bearer " + self.evidence_token)],
        ):
            self.assertEqual(self.client.get("/fixture/identity", headers=headers).status_code, 401)

    def test_configuration_fails_closed(self):
        duplicate_id = [self.records[0], {**self.records[1], "client_id": self.portal_id}]
        duplicate_digest = [self.records[0], {**self.records[1], "token_sha256": self.records[0]["token_sha256"]}]
        bad_scope = [{**self.records[0], "scopes": ["admin"]}]
        for raw in ("", "[]", "{", json.dumps(duplicate_id), json.dumps(duplicate_digest), json.dumps(bad_scope)):
            with patch.dict(os.environ, {"ORQEVIA_INTEGRATION_CLIENTS_JSON": raw}):
                response = self.client.get("/fixture/identity", headers=self.headers(self.portal_token))
                self.assertEqual(response.status_code, 503)
                self.assertNotIn(self.portal_token, response.text)
        with patch.dict(os.environ, {"ORQEVIA_INTEGRATION_TOKEN": "ambiguous-shared-token"}):
            self.assertEqual(
                self.client.get("/fixture/identity", headers=self.headers(self.portal_token)).status_code, 503
            )

    def test_shared_mode_retains_compatibility_without_individual_identity(self):
        with patch.dict(
            os.environ,
            {
                "ORQEVIA_INTEGRATION_AUTH_MODE": "shared",
                "ORQEVIA_INTEGRATION_TOKEN": "synthetic-shared",
                "ORQEVIA_INTEGRATION_CLIENTS_JSON": "",
            },
        ):
            response = self.client.get("/fixture/identity", headers=self.headers("synthetic-shared"))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"client_id": None})
            with patch.object(velyqua_api, "deliver_pending_portal_results", return_value={"status": "fixture"}):
                response = self.client.post(
                    "/api/integrations/portal/results/flush", headers=self.headers("synthetic-shared")
                )
                self.assertEqual(response.status_code, 200)
