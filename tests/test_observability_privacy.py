"""Regression tests for sanitized HTTP and internal-span failure telemetry."""

import unittest
from threading import Thread
from urllib.request import Request, urlopen
from unittest.mock import patch

from fastapi import FastAPI, Response
from fastapi.testclient import TestClient
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from app import observability
from scripts.verify_observability import LoopbackReceiver

SENTINEL = "synthetic-private-error-marker-never-export"


class LoopbackReceiverTests(unittest.TestCase):
    def test_capture_is_isolated_per_server(self):
        with LoopbackReceiver() as first, LoopbackReceiver() as second:
            thread = Thread(target=first.serve_forever, daemon=True)
            thread.start()
            try:
                request = Request(f"http://127.0.0.1:{first.server_port}/v1/traces",
                                  data=b"synthetic-fixture", method="POST")
                with urlopen(request, timeout=3) as response:
                    self.assertEqual(response.status, 200)
                self.assertEqual(first.requests, [("/v1/traces", b"synthetic-fixture")])
                self.assertEqual(second.requests, [])
            finally:
                first.shutdown()
                thread.join(timeout=3)


class TelemetryPrivacyTests(unittest.TestCase):
    def setUp(self):
        self.exporter = InMemorySpanExporter()
        self.traces = TracerProvider()
        self.traces.add_span_processor(SimpleSpanProcessor(self.exporter))
        self.reader = InMemoryMetricReader()
        self.metrics = MeterProvider(metric_readers=[self.reader])
        self.addCleanup(self.traces.shutdown)
        self.addCleanup(self.metrics.shutdown)

    def test_internal_exception_preserves_error_without_raw_telemetry(self):
        with patch.object(observability, "_TRACER", self.traces.get_tracer("fixture")):
            with self.assertRaisesRegex(RuntimeError, SENTINEL):
                with observability.span("fixture.failure"):
                    raise RuntimeError(SENTINEL)
        finished = self.exporter.get_finished_spans()
        self.assertEqual(len(finished), 1)
        span = finished[0]
        self.assertEqual(span.status.status_code, StatusCode.ERROR)
        self.assertEqual(span.attributes["error_code"], "INTERNAL_ERROR")
        self.assertFalse(span.events)
        self.assertNotIn(SENTINEL, span.to_json())

    def test_http_status_metrics_and_sanitized_unhandled_exception(self):
        app = FastAPI()
        app.add_middleware(
            observability.ObservabilityMiddleware,
            tracer_instance=self.traces.get_tracer("fixture"),
            meter_instance=self.metrics.get_meter("fixture"),
        )

        @app.post("/api/fixture/{code}")
        def fixture(code: int):
            if code == 500:
                raise RuntimeError(SENTINEL)
            return Response(status_code=code)

        codes = (200, 401, 429, 503, 500)
        with TestClient(app, raise_server_exceptions=False) as client:
            for code in codes:
                result = client.post(
                    f"/api/fixture/{code}",
                    params={"private": SENTINEL},
                    headers={"Authorization": f"Bearer {SENTINEL}"},
                    json={"prompt": SENTINEL},
                )
                self.assertEqual(result.status_code, code)

        spans = self.exporter.get_finished_spans()
        self.assertEqual(len(spans), len(codes))
        for item in spans:
            code = item.attributes["http.response.status_code"]
            self.assertIn(code, codes)
            self.assertEqual(item.attributes["route_class"], "api")
            self.assertNotIn(SENTINEL, item.to_json())
            self.assertFalse(item.events)
            if code >= 500:
                self.assertEqual(item.status.status_code, StatusCode.ERROR)
        failed = next(item for item in spans if item.attributes["http.response.status_code"] == 500)
        self.assertEqual(failed.attributes["error_code"], "INTERNAL_ERROR")

        data = self.reader.get_metrics_data()
        self.assertIsNotNone(data)
        self.assertNotIn(SENTINEL, data.to_json())
        metrics = {
            item.name: item.data.data_points
            for resource in data.resource_metrics
            for scope in resource.scope_metrics
            for item in scope.metrics
        }
        for name in ("orqevia.http.server.requests", "orqevia.http.server.duration"):
            points = metrics[name]
            self.assertEqual({point.attributes["http.response.status_code"] for point in points}, set(codes))
            for point in points:
                self.assertEqual(point.attributes["route_class"], "api")
                if name.endswith("requests"):
                    self.assertEqual(point.value, 1)
                else:
                    self.assertEqual(point.count, 1)
                    self.assertGreaterEqual(point.sum, 0)


if __name__ == "__main__":
    unittest.main()
