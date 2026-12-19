"""Actual bounded DAG and artifact receipts; network responses are wire fixtures."""

import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import uuid

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import fabric_research, forecast_workflow as workflow, operational_workflows
from app.action_records import close_ledgers
from app.artifact_factory import ArtifactFactory
from app.workspace_observation import _forecast_composition

# WDI/ILO historical estimates as displayed to two decimals by the secondary
# public table at https://invokely.ai/en/unemployment-rate/world (2026-10-08).
# Neither a raw World Bank response nor real-time vintage-by-vintage data.
VALUES = [
    5.12,
    5.28,
    5.54,
    5.79,
    5.92,
    5.98,
    6.01,
    6.16,
    6.28,
    6.11,
    6.19,
    6.41,
    6.48,
    6.33,
    6.22,
    5.97,
    5.77,
    5.82,
    6.41,
    6.28,
    6.15,
    6.15,
    6.10,
    5.96,
    6.00,
    5.97,
    5.90,
    5.76,
    5.59,
    6.59,
    6.05,
    5.23,
    4.85,
    4.81,
    4.79,
]


def request(values=VALUES, **overrides):
    return {
        "objective": "Forecast world unemployment in 2027",
        "target_year": 2027,
        "historical_cutoff": 2025,
        "source_mode": "supplied_snapshot",
        "snapshot": {
            "source_url": "https://invokely.ai/en/unemployment-rate/world",
            "vintage_date": "2026-10-08",
            "rows": [{"year": year, "value": val} for year, val in enumerate(values, 1991)],
        },
        **overrides,
    }


def wire(values=VALUES):
    return [
        {"page": 1, "pages": 1, "total": len(values), "sourceid": "2", "lastupdated": "2026-10-08"},
        [
            {
                "indicator": {"id": "SL.UEM.TOTL.ZS"},
                "countryiso3code": "WLD",
                "date": str(year),
                "obs_status": "",
                "value": value,
            }
            for year, value in reversed(list(enumerate(values, 1991)))
        ],
    ]


class ForecastCompositionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(
            os.environ,
            {
                "ORQEVIA_DATA_DIR": self.temp.name,
                "ORQEVIA_OPEN_ACCESS": "0",
                "ORQEVIA_SPINE_TOKEN": "forecast-owner-fixture",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(close_ledgers)

    def execute(self, body=None):
        task = str(uuid.uuid4())
        result = operational_workflows.execute_workflow(
            workflow.ForecastWorkflowRequest.model_validate(body or request()), parent_task_id=task
        )
        steps = [{"capability": "workflow." + workflow.TEMPLATE, "revision": 0, "dispatch": {"workflow": result}}]
        return task, result, steps, _forecast_composition(task, 0, steps)

    def test_real_history_fails_gate_without_tuning_holdout(self):
        task, result, steps, obs = self.execute()
        self.assertEqual(result["status"], "COMPLETED")
        self.assertEqual(result["validation"], "FAIL")
        self.assertEqual([row["status"] for row in result["tasks"].values()], ["COMPLETED"] * 5)
        self.assertEqual(result["metrics"]["model_calls"], 0)
        meta, raw = ArtifactFactory(Path(self.temp.name) / "artifacts").retrieve(result["artifacts"][0]["artifact_id"])
        self.assertEqual(meta["task_id"], task)
        self.assertEqual(hashlib.sha256(raw).hexdigest(), meta["sha256"])
        report = json.loads(raw)
        prediction = report["forecast"]
        self.assertEqual(prediction["point_percent"], 4.79)
        self.assertEqual((prediction["empirical_lower_percent"], prediction["empirical_upper_percent"]), (4.34, 5.24))
        self.assertEqual(prediction["holdout_coverage_count"], 6)
        self.assertEqual(prediction["holdout_mae_pp"], 0.496)
        self.assertEqual((prediction["calibration_last_target"], prediction["holdout_first_target"]), (2014, 2016))
        self.assertEqual(report["verification"]["arithmetic"], "LOCAL_RATIONAL_REPRODUCED")
        self.assertFalse(report["accepted_operational_outcome"])
        self.assertFalse(report["action_authorized"])
        self.assertEqual(obs["qualification"], "HISTORICAL_GATE_FAILED")
        self.assertEqual(obs["qualification_evidence"]["holdout_coverage_count"], 6)
        self.assertEqual(obs["authority_engine_attestation"], "NOT_ESTABLISHED")
        self.assertNotIn("rows", json.dumps(obs))
        self.assertNotIn("source_url", json.dumps(obs))
        self.assertIsNone(_forecast_composition(task, 1, steps))

    def test_pass_is_only_provisional(self):
        _, result, _, obs = self.execute(request([5.0] * 35))
        self.assertEqual(result["qualification"], "PROVISIONAL_HISTORICAL_ONLY")
        self.assertEqual(obs["qualification_evidence"]["holdout_coverage_count"], 10)
        self.assertEqual(obs["authority_engine_attestation"], "NOT_ESTABLISHED")

    def test_duplicate_gap_and_future_history_block_all_downstream(self):
        for mutation in ("duplicate", "gap", "future"):
            with self.subTest(mutation=mutation):
                body = request()
                rows = body["snapshot"]["rows"]
                if mutation == "duplicate":
                    rows[-1]["year"] = 2024
                if mutation == "gap":
                    rows.pop(9)
                if mutation == "future":
                    rows[-1]["year"] = 2027
                _, result, _, obs = self.execute(body)
                self.assertEqual(result["tasks"]["validate_history"]["status"], "FAILED")
                self.assertEqual(result["tasks"]["predict"]["status"], "BLOCKED")
                self.assertEqual(result["artifacts"], [])
                self.assertEqual(obs["status"], "COMPLETED_WITH_FAILURES")

    def test_oracle_rejects_mutated_result(self):
        producer = workflow.forecast_annual_rate
        for key, value in [
            ("point_percent", 5.0),
            ("holdout_coverage_count", 10),
            ("historical_gate", "PASS"),
            ("probability_guarantee", True),
            ("calibration_last_target", 2015),
            ("holdout_mae_pp", 0.0),
        ]:
            with (
                self.subTest(field=key),
                patch.object(
                    workflow,
                    "forecast_annual_rate",
                    side_effect=lambda *args, **kwargs: {**producer(*args, **kwargs), key: value},
                ),
            ):
                _, result, _, obs = self.execute()
                self.assertEqual(result["tasks"]["verify"]["status"], "FAILED")
                self.assertEqual(result["artifacts"], [])
                self.assertEqual(obs["qualification"], "UNAVAILABLE")

    def test_projection_rejects_forged_claim(self):
        task, _, steps, _ = self.execute()
        for field, value in [
            ("workflow_run_id", str(uuid.uuid4())),
            ("authority_engine_attestation", "VERIFIED"),
            ("qualification", "PROVISIONAL_HISTORICAL_ONLY"),
        ]:
            altered = copy.deepcopy(steps)
            altered[0]["dispatch"]["workflow"][field] = value
            self.assertEqual(_forecast_composition(task, 0, altered)["status"], "INVALID_RECEIPT")

    def test_primary_network_failure_no_snapshot_or_model_fallback(self):
        with patch.object(
            workflow, "fetch_world_unemployment", side_effect=fabric_research.ResearchUnavailable("NETWORK")
        ):
            _, result, _, obs = self.execute(request(source_mode="world_bank", snapshot=None))
        self.assertEqual(result["tasks"]["research"]["status"], "FAILED")
        self.assertEqual(result["artifacts"], [])
        self.assertEqual(obs["stages"][0]["failure_code"], "ResearchUnavailable")

    def test_strict_named_route_http_and_no_implicit_source(self):
        body = request()
        parsed = operational_workflows.from_objective(
            body["objective"], json.dumps({k: v for k, v in body.items() if k != "objective"})
        )
        self.assertIsInstance(parsed, workflow.ForecastWorkflowRequest)
        app = FastAPI()
        app.include_router(operational_workflows.router)
        with TestClient(app) as client:
            headers = {"Authorization": "Bearer forecast-owner-fixture"}
            for malformed in (
                dict(body, target_year=True),
                dict(body, target_year=2028),
                dict(body, source_mode="world_bank"),
                dict(body, snapshot=None),
                dict(body, historical_cutoff=2027),
            ):
                self.assertEqual(
                    client.post("/api/workflows/objectives", json=malformed, headers=headers).status_code, 422
                )
            self.assertEqual(client.post("/api/workflows/objectives", json=body).status_code, 401)
            self.assertEqual(client.post("/api/workflows/objectives", json=body, headers=headers).status_code, 201)
        with self.assertRaises(HTTPException) as error:
            operational_workflows.from_objective(body["objective"], '{"target_year":2027,"target_year":2027}')
        self.assertEqual(error.exception.status_code, 422)


class FixedSourceTests(unittest.TestCase):
    @staticmethod
    def fetch(data, status=200, headers=None):
        calls = []

        def handler(req):
            calls.append(req)
            return httpx.Response(
                status, headers=headers or {"Content-Type": "application/json"}, content=json.dumps(data).encode()
            )

        return fabric_research.fetch_world_unemployment(2025, _transport=httpx.MockTransport(handler)), calls

    def test_typed_response_digest_and_exact_endpoint(self):
        data = wire()
        value, calls = self.fetch(data)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].url.host, "api.worldbank.org")
        self.assertEqual(calls[0].url.params["date"], "1991:2025")
        self.assertEqual(value["rows"][-1], {"year": 2025, "value": 4.79})
        self.assertEqual(value["source"]["raw_sha256"], hashlib.sha256(json.dumps(data).encode()).hexdigest())
        self.assertEqual(value["source"]["external_fact_verification"], "NOT_ESTABLISHED")

    def test_bad_wire_inputs(self):
        for mutation in (
            "indicator",
            "geography",
            "projection",
            "duplicate",
            "null",
            "bool",
            "pagination",
            "vintage",
            "partial",
            "future",
        ):
            data = wire()
            if mutation == "indicator":
                data[1][0]["indicator"]["id"] = "BAD"
            if mutation == "geography":
                data[1][0]["countryiso3code"] = "USA"
            if mutation == "projection":
                data[1][0]["obs_status"] = "F"
            if mutation == "duplicate":
                data[1][0]["date"] = data[1][1]["date"]
            if mutation == "null":
                data[1][0]["value"] = None
            if mutation == "bool":
                data[1][0]["value"] = True
            if mutation == "pagination":
                data[0]["pages"] = 2
            if mutation == "vintage":
                data[0]["lastupdated"] = "2025-01-01"
            if mutation == "partial":
                data[1].pop()
            if mutation == "future":
                data[1][0]["date"] = "2027"
            with self.subTest(mutation=mutation), self.assertRaises(fabric_research.ResearchUnavailable):
                self.fetch(data)

    def test_redirect_and_general_allowlist(self):
        with self.assertRaises(fabric_research.ResearchUnavailable):
            self.fetch(wire(), 302, {"Location": "https://example.com/"})
        with self.assertRaises(ValueError):
            fabric_research._approved_url("https://api.worldbank.org/other")


if __name__ == "__main__":
    unittest.main()
