"""Independent gateway boundary: no owner routes, no live model calls."""

import asyncio
import hashlib
import json
import os
from pathlib import Path
import secrets
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import gateway_qualification, integration_auth, integration_records, observability
from app.openai_deepseek_providers import DeepSeekChatProvider


class GatewayQualificationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        tenant_root = root / "tenants"
        tenant_root.mkdir(mode=0o700)
        tenant = uuid4()
        (tenant_root / f"{tenant}.sqlite3").touch(mode=0o600)
        identity, other = uuid4(), uuid4()
        self.token, self.other = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        now = int(time.time())
        records = [
            {
                "client_id": str(client),
                "scopes": [scope],
                "credentials": [
                    {
                        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
                        "not_before": now - 60,
                        "expires_at": now + 3600,
                        "revoked": False,
                    }
                ],
            }
            for client, scope, token in ((identity, "gateway", self.token), (other, "portal", self.other))
        ]
        keyfile = root / "clients.json"
        keyfile.touch(mode=0o600)
        keyfile.write_text(json.dumps(records))
        self.identity = identity
        self.headers = {"Authorization": "Bearer " + self.token}
        for context in (
            patch.object(integration_auth, "_CLIENT_FILE", str(keyfile)),
            patch.object(integration_records, "_TENANT_ROOT", tenant_root),
            patch.dict(
                os.environ,
                {
                    "ORQEVIA_GATEWAY_MODE": "qualification",
                    "ORQEVIA_OPEN_ACCESS": "0",
                    "ORQEVIA_INTEGRATION_AUTH_MODE": "scoped-file",
                    "ORQEVIA_INTEGRATION_TOKEN": "",
                    "ORQEVIA_INTEGRATION_CLIENTS_JSON": "",
                    "ORQEVIA_INTEGRATION_QUOTA_MODE": "local-staging",
                    "ORQEVIA_INTEGRATION_RECORD_MODE": "tenant-staging",
                    "ORQEVIA_INTEGRATION_TENANT_BINDINGS_JSON": json.dumps({str(identity): str(tenant)}),
                    "ORQEVIA_LOCAL_ONLY": "0",
                    "ORQEVIA_CHINA_CLOUD": "1",
                    "ORQEVIA_INDEPENDENT_AI": "1",
                },
            ),
        ):
            context.start()
            self.addCleanup(context.stop)
        quota = patch.object(gateway_qualification, "enforce_quota", side_effect=lambda principal: principal)
        self.quota = quota.start()
        self.addCleanup(quota.stop)
        self.client = TestClient(gateway_qualification.app)
        self.addCleanup(self.client.close)

    def test_calculation_with_actual_sdk_and_scoped_admission(self):
        path = "/v1/qualification/calculate"
        body = {"quantity": 800, "units_per_batch": 70}
        self.assertEqual(self.client.post(path, json=body).status_code, 401)
        self.assertEqual(
            self.client.post(path, json=body, headers={"Authorization": "Bearer " + self.other}).status_code, 403
        )
        self.quota.assert_not_called()
        result = self.client.post(path, json=body, headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()["result"]["batches"], 12)
        self.assertEqual(result.json()["receipt_check"]["verdict"], "VALID")
        self.assertEqual(result.json()["tampered_receipt_check"]["verdict"], "INVALID")
        self.assertEqual(self.quota.call_args.args[0].client_id, self.identity)
        for route in ("/docs", "/openapi.json", "/pwa/", "/api/integrations/portal/experiments", "/health"):
            self.assertEqual(self.client.get(route, headers=self.headers).status_code, 404)

    def test_body_bound_rejects_oversize_before_admission_and_recovers(self):
        path = "/v1/qualification/calculations"
        body = {"quantity": 800, "units_per_batch": 70, "request_id": str(uuid4())}
        marker = "synthetic-private-body-marker"
        encoded = json.dumps({**body, "padding": marker + "x" * 8192}).encode()
        headers = {**self.headers, "Content-Type": "application/json"}
        with patch.object(gateway_qualification, "record_calculation") as record:
            for content in (encoded, iter((encoded[:4096], encoded[4096:]))):
                response = self.client.post(path, content=content, headers=headers)
                self.assertEqual(response.status_code, 413)
                self.assertEqual(response.json(), {"detail": "gateway request too large"})
                self.assertNotIn(marker, response.text)
            record.assert_not_called()
            self.quota.assert_not_called()
        result = self.client.post(path, json=body, headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertFalse(result.json()["replay"])

    def test_body_read_deadline_and_exact_size_boundary(self):
        path = "/v1/qualification/calculations"
        body = {"quantity": 800, "units_per_batch": 70, "request_id": str(uuid4())}
        encoded = json.dumps(body).encode()
        headers = {**self.headers, "Content-Type": "application/json"}

        async def slow_body():
            yield encoded[:10]
            await asyncio.sleep(1)
            yield encoded[10:]

        async def exercise():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=gateway_qualification.app), base_url="http://fixture"
            ) as client:
                with patch.object(gateway_qualification, "_BODY_TIMEOUT_SECONDS", 0.05):
                    response = await client.post(path, content=slow_body(), headers=headers)
                self.assertEqual(response.status_code, 408, response.text)
                self.assertEqual(response.json(), {"detail": "gateway request timeout"})

        with patch.object(gateway_qualification, "record_calculation") as record:
            asyncio.run(exercise())
            record.assert_not_called()
            self.quota.assert_not_called()
        # JSON whitespace is valid; the exact raw byte limit remains admissible.
        padded = encoded.ljust(8192, b" ")
        response = self.client.post(path, content=padded, headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["replay"])
        self.quota.assert_called_once()

    def test_no_quota_or_invalid_mode_fails_closed(self):
        path = "/v1/qualification/calculate"
        body = {"quantity": 800, "units_per_batch": 70}
        with patch.dict(os.environ, {"ORQEVIA_INTEGRATION_QUOTA_MODE": "off"}):
            self.assertEqual(self.client.post(path, json=body, headers=self.headers).status_code, 503)
        self.quota.assert_not_called()
        self.quota.side_effect = HTTPException(429, "integration quota exceeded", headers={"Retry-After": "60"})
        with patch.object(gateway_qualification, "execute") as execution:
            response = self.client.post(path, json=body, headers=self.headers)
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers["Retry-After"], "60")
            execution.assert_not_called()

    def test_owner_open_access_mode_blocks_all_gateway_operations(self):
        request_id = str(uuid4())
        calculation = {"quantity": 800, "units_per_batch": 70}
        plan = {"provider_id": "fixture", "allow_cloud": True, "data_classification": "CLOUD_PERMITTED"}
        requests = (
            ("POST", "/v1/qualification/calculate", calculation),
            ("POST", "/v1/qualification/calculations", {**calculation, "request_id": request_id}),
            ("GET", "/v1/qualification/calculations/" + request_id, None),
            ("POST", "/v1/qualification/provider-plan", plan),
            ("POST", "/v1/qualification/provider-reserve", {**plan, "request_id": request_id}),
        )
        with (
            patch.object(gateway_qualification, "record_store") as store,
            patch.object(gateway_qualification, "execute") as execution,
            patch.object(gateway_qualification, "load_catalog") as catalog,
            patch.object(gateway_qualification, "reserve_budget") as reserve,
            patch.object(gateway_qualification, "record_calculation") as record,
            patch.object(gateway_qualification, "read_calculation") as read,
        ):
            for value in ("1", "true", "yes", "on", " TRUE "):
                with patch.dict(os.environ, {"ORQEVIA_OPEN_ACCESS": value}):
                    for method, path, body in requests:
                        with self.subTest(value=value, method=method, path=path):
                            response = self.client.request(method, path, json=body, headers=self.headers)
                            self.assertEqual(response.status_code, 503)
                            self.assertEqual(response.json(), {"detail": "gateway qualification unavailable"})
            for operation in (store, self.quota, execution, catalog, reserve, record, read):
                operation.assert_not_called()
        response = self.client.post("/v1/qualification/calculate", json=calculation, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)

    def test_provider_plan_uses_real_policy_and_budget_no_dispatch(self):
        entry = {
            "id": "fixture",
            "provider_kind": "deepseek_chat",
            "endpoint": DeepSeekChatProvider.ENDPOINT,
            "secret_ref": DeepSeekChatProvider.SECRET_REF,
            "enabled": True,
            "qualification_status": "QUALIFIED",
            "location": "cloud",
            "capabilities": ["text_generation"],
            "model": "synthetic-model",
            "tier": "MINI",
            "context_tokens": 8192,
            "output_tokens": 128,
            "input_usd_million": "1",
            "output_usd_million": "1",
        }
        path = "/v1/qualification/provider-plan"
        body = {"provider_id": "fixture", "allow_cloud": True, "data_classification": "CLOUD_PERMITTED"}
        with patch.object(gateway_qualification, "load_catalog", return_value=[entry]) as catalog:
            with patch.dict(os.environ, {"ORQEVIA_LOCAL_ONLY": "1"}):
                self.assertEqual(self.client.post(path, json=body, headers=self.headers).status_code, 403)
                catalog.assert_not_called()
            response = self.client.post(path, json=body, headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["state"], "PLAN_ONLY")
            for key in ("budget_reserved", "provider_called", "execution_authorized"):
                self.assertIs(response.json()[key], False)
            for change in (
                {"fallback_ids": ["other"]},
                {"output_tokens": 129},
                {"output_usd_million": "1000000"},
                {"qualification_status": "UNVERIFIED"},
                {"endpoint": "https://untrusted.invalid"},
            ):
                catalog.return_value = [{**entry, **change}]
                self.assertEqual(self.client.post(path, json=body, headers=self.headers).status_code, 403)
            result = self.client.post(path, json={**body, "prompt": "synthetic-private-marker"}, headers=self.headers)
            self.assertEqual(result.status_code, 422)
            self.assertNotIn("synthetic-private-marker", result.text)
            catalog.return_value = [entry]
            reservation = {**body, "request_id": str(uuid4())}
            path = "/v1/qualification/provider-reserve"
            with patch.object(gateway_qualification, "reserve_budget", return_value="RESERVED") as reserve:
                response = self.client.post(path, json=reservation, headers=self.headers)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["state"], "QUALIFICATION_RESERVED")
                self.assertIs(response.json()["budget_reserved"], True)
                self.assertIs(response.json()["execution_authorized"], False)
                self.assertIs(response.json()["provider_called"], False)
                self.assertIs(response.json()["billable"], False)
                self.assertEqual(str(reserve.call_args.args[1]), reservation["request_id"])
                reserve.return_value = "REPLAY"
                self.assertEqual(
                    self.client.post(path, json=reservation, headers=self.headers).json()["state"],
                    "QUALIFICATION_REPLAY",
                )
                self.assertEqual(reserve.call_args_list[0].args[2], reserve.call_args_list[1].args[2])
                catalog.return_value = [{**entry, "qualification_status": "UNVERIFIED"}]
                self.assertEqual(self.client.post(path, json=reservation, headers=self.headers).status_code, 403)
                self.assertEqual(reserve.call_count, 2)

    def test_recorded_calculation_and_retrieval(self):
        request = str(uuid4())
        path = "/v1/qualification/calculations"
        body = {"quantity": 800, "units_per_batch": 70, "request_id": request}
        response = self.client.post(path, json=body, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        first = response.json()
        self.assertFalse(first["replay"])
        self.assertEqual(first["record"]["result"]["batches"], 12)
        self.assertFalse(first["record"]["billable"])
        response = self.client.post(path, json=body, headers=self.headers)
        self.assertEqual(response.json(), {"record": first["record"], "replay": True})
        self.assertEqual(
            self.client.get(path + "/" + request, headers=self.headers).json(), {"record": first["record"]}
        )
        self.assertEqual(self.client.get(path + "/" + request).status_code, 401)
        self.assertEqual(self.client.post(path, json={**body, "quantity": 900}, headers=self.headers).status_code, 409)

    def test_provider_configuration_outage_does_not_block_deterministic_work(self):
        plan = {"provider_id": "fixture", "allow_cloud": True, "data_classification": "CLOUD_PERMITTED"}
        calculation = {"quantity": 800, "units_per_batch": 70, "request_id": str(uuid4())}
        path = "/v1/qualification/calculations"
        with (
            patch.object(gateway_qualification, "load_catalog", side_effect=OSError("private-marker")) as catalog,
            patch.object(gateway_qualification, "reserve_budget") as reserve,
        ):
            response = self.client.post("/v1/qualification/provider-plan", json=plan, headers=self.headers)
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"detail": "provider configuration unavailable"})
            response = self.client.post(
                "/v1/qualification/provider-reserve",
                json={**plan, "request_id": str(uuid4())},
                headers=self.headers,
            )
            self.assertEqual(response.status_code, 503)
            reserve.assert_not_called()
            self.assertEqual(catalog.call_count, 2)
            self.assertEqual(self.client.post(path, json=calculation).status_code, 401)
            response = self.client.post(path, json=calculation, headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            record = response.json()["record"]
            self.assertEqual(record["result"]["batches"], 12)
            self.assertFalse(record["provider_called"])
            self.assertFalse(record["billable"])
            receipt_path = path + "/" + calculation["request_id"]
            self.assertEqual(self.client.get(receipt_path, headers=self.headers).json(), {"record": record})
            self.quota.side_effect = HTTPException(429, "integration quota exceeded")
            self.assertEqual(self.client.post(path, json=calculation, headers=self.headers).status_code, 429)
            self.assertEqual(self.client.get(receipt_path, headers=self.headers).status_code, 429)
            self.assertEqual(catalog.call_count, 2)
            reserve.assert_not_called()

    def test_interrupted_calculation_rolls_back_and_can_retry(self):
        path = "/v1/qualification/calculations"
        body = {"quantity": 800, "units_per_batch": 70, "request_id": str(uuid4())}
        receipt_path = path + "/" + body["request_id"]
        with patch("app.gateway_receipts.execute", side_effect=ValueError("private-marker")) as execution:
            failed = self.client.post(path, json=body, headers=self.headers)
            self.assertEqual(failed.status_code, 503)
            self.assertEqual(failed.json(), {"detail": "gateway execution record unavailable"})
            execution.assert_called_once()
            self.assertEqual(self.client.get(receipt_path, headers=self.headers).status_code, 404)
        recovered = self.client.post(path, json=body, headers=self.headers)
        self.assertEqual(recovered.status_code, 200, recovered.text)
        first = recovered.json()
        self.assertFalse(first["replay"])
        self.assertEqual(first["record"]["result"]["batches"], 12)
        self.assertEqual(self.client.get(receipt_path, headers=self.headers).json(), {"record": first["record"]})
        replay = self.client.post(path, json=body, headers=self.headers)
        self.assertEqual(replay.json(), {"record": first["record"], "replay": True})

    def test_gateway_observability_privacy_and_recovery_signals(self):
        from opentelemetry.sdk.metrics import MeterProvider
        from opentelemetry.sdk.metrics.export import InMemoryMetricReader
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

        for key, expected in observability.PRIVACY_FASTAPI_TELEMETRY.items():
            self.assertEqual(gateway_qualification.app._telemetry[key], expected)

        exporter = InMemorySpanExporter()
        traces = TracerProvider()
        traces.add_span_processor(SimpleSpanProcessor(exporter))
        reader = InMemoryMetricReader()
        metrics = MeterProvider(metric_readers=[reader])
        self.addCleanup(traces.shutdown)
        self.addCleanup(metrics.shutdown)
        app = FastAPI(
            telemetry=observability.PRIVACY_FASTAPI_TELEMETRY,
            middleware=list(gateway_qualification.app.user_middleware),
        )
        app.exception_handlers.update(gateway_qualification.app.exception_handlers)
        app.include_router(gateway_qualification.app.router)
        app.add_middleware(
            observability.ObservabilityMiddleware,
            tracer_instance=traces.get_tracer("gateway-fixture"),
            meter_instance=metrics.get_meter("gateway-fixture"),
        )
        marker = "private-gateway-sentinel-never-export"
        request_id = str(uuid4())
        path = "/v1/qualification/calculations"
        body = {"quantity": 800, "units_per_batch": 70, "request_id": request_id}
        params = {"private": marker}
        with TestClient(app) as client:
            self.assertEqual(client.post(path, json=body, params=params).status_code, 401)
            self.assertEqual(
                client.post(path, json={**body, "private": marker}, headers=self.headers, params=params).status_code,
                422,
            )
            with patch.dict(os.environ, {"ORQEVIA_INTEGRATION_QUOTA_MODE": "off"}):
                self.assertEqual(client.post(path, json=body, headers=self.headers, params=params).status_code, 503)
            self.quota.side_effect = HTTPException(429, "integration quota exceeded")
            self.assertEqual(client.post(path, json=body, headers=self.headers, params=params).status_code, 429)
            self.quota.side_effect = lambda principal: principal
            created = client.post(path, json=body, headers=self.headers, params=params)
            self.assertEqual(created.status_code, 200)
            recovered = client.get(path + "/" + request_id, headers=self.headers, params=params)
            self.assertEqual(recovered.status_code, 200)
            self.assertEqual(recovered.json()["record"], created.json()["record"])
            self.assertEqual(client.request("PRIVATE-METHOD", path, params=params).status_code, 405)

        spans = exporter.get_finished_spans()
        expected_codes = {200, 401, 405, 422, 429, 503}
        self.assertEqual(len(spans), 7)
        self.assertEqual({item.attributes["http.response.status_code"] for item in spans}, expected_codes)
        self.assertEqual({item.attributes["route_class"] for item in spans}, {"qualification_gateway"})
        self.assertEqual({item.attributes["http.method"] for item in spans}, {"GET", "POST", "OTHER"})
        for item in spans:
            self.assertFalse(item.events)
            for secret in (marker, self.token, request_id, "PRIVATE-METHOD"):
                self.assertNotIn(secret, item.to_json())
        data = reader.get_metrics_data()
        self.assertIsNotNone(data)
        for secret in (marker, self.token, request_id, "PRIVATE-METHOD"):
            self.assertNotIn(secret, data.to_json())
        by_name = {
            metric.name: metric.data.data_points
            for resource in data.resource_metrics
            for scope in resource.scope_metrics
            for metric in scope.metrics
        }
        for name in ("orqevia.http.server.requests", "orqevia.http.server.duration"):
            self.assertEqual(
                {point.attributes["http.response.status_code"] for point in by_name[name]},
                expected_codes,
            )
        print("GATEWAY_OBSERVABILITY: bounded route/status metrics and private-data exclusion PASS")
