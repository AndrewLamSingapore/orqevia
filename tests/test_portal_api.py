import os
import tempfile
import unittest
from unittest.mock import patch

_TMP = tempfile.TemporaryDirectory()
os.environ["ORQEVIA_DATA_DIR"] = _TMP.name

from fastapi import FastAPI
from fastapi.testclient import TestClient
from app import portal_api
app = FastAPI(); app.include_router(portal_api.router)


PAYLOAD = {
    "candidate": {
        "schema_version": "1.0",
        "candidate_id": "PTL-EXP-API-001",
        "source": "the-portal",
        "title": "Aquarium sensor experiment",
        "question": "Can continuous signals improve early warning?",
        "hypothesis": "Sensor fusion may improve early warning.",
        "node_ids": ["PTL-A"],
        "concepts": ["aquarium", "sensor"],
        "provenance": ["source-supported baseline"],
        "evidence_boundary": "No physical outcome has yet been demonstrated.",
        "status": "proposed"
    }
}


class PortalApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = TestClient(app)

    def setUp(self):
        token_env = patch.dict(os.environ, {"ORQEVIA_INTEGRATION_TOKEN": "test-integration-token"})
        token_env.start()
        self.addCleanup(token_env.stop)
        self.auth = {"Authorization": "Bearer test-integration-token"}

    def test_ingest_get_and_idempotency(self):
        first = self.client.post("/api/integrations/portal/experiments", json=PAYLOAD, headers=self.auth)
        self.assertEqual(first.status_code, 200, first.text)
        body = first.json()
        self.assertFalse(body["idempotent"])
        self.assertEqual(body["experiment_spec"]["target_system"], "velyqua")
        self.assertNotEqual(body["experiment_spec"]["approval_state"], "approved")

        second = self.client.post("/api/integrations/portal/experiments", json=PAYLOAD, headers=self.auth)
        self.assertEqual(second.status_code, 200)
        self.assertTrue(second.json()["idempotent"])

        fetched = self.client.get("/api/integrations/portal/experiments/PTL-EXP-API-001", headers=self.auth)
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json()["experiment_spec"]["experiment_id"], body["experiment_spec"]["experiment_id"])

    def test_rejects_untrusted_source(self):
        bad = {"candidate": dict(PAYLOAD["candidate"], source="other")}
        response = self.client.post("/api/integrations/portal/experiments", json=bad, headers=self.auth)
        self.assertEqual(response.status_code, 422)

    def test_every_portal_route_denies_missing_invalid_and_duplicate_auth(self):
        base = "/api/integrations/portal/experiments"
        for method, path in (("POST", base), ("GET", base), ("GET", base + "/PTL-EXP-API-001")):
            for headers in (
                {},
                {"Authorization": "Bearer wrong"},
                [("Authorization", "Bearer test-integration-token"), ("Authorization", "Bearer wrong")],
                [("Authorization", "Bearer test-integration-token"), ("Authorization", "Bearer test-integration-token")],
                [(b"authorization", b"Bearer \xe9")],
            ):
                with self.subTest(method=method, path=path, headers=headers):
                    with patch.object(portal_api, "ensure_portal_schema") as storage:
                        result = self.client.request(method, path, headers=headers, json=PAYLOAD if method == "POST" else None)
                        self.assertEqual(result.status_code, 401, result.text)
                        storage.assert_not_called()

    def test_missing_token_fails_closed(self):
        with patch.dict(os.environ, {"ORQEVIA_INTEGRATION_TOKEN": ""}):
            with patch.object(portal_api, "ensure_portal_schema") as storage:
                result = self.client.get("/api/integrations/portal/experiments", headers=self.auth)
                self.assertEqual(result.status_code, 503)
                storage.assert_not_called()


if __name__ == "__main__":
    unittest.main()
