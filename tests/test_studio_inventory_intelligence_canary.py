"""Offline contract tests for the owner-only inventory requirements canary."""

import copy
import json

import unittest

from scripts.studio_inventory_intelligence_canary import AGENT, CAPABILITY, observe, request_body, validate_spec


TASK = "00000000-0000-4000-8000-000000000001"
JOB = "00000000-0000-4000-8000-000000000002"
SPEC = {
    "version": 1,
    "template": "inventory",
    "title": "Workshop Stock",
    "record": "Item",
    "fields": [
        {"id": "name", "type": "text", "label": "Name"},
        {"id": "quantity", "type": "integer", "label": "Quantity"},
        {"id": "minimum", "type": "integer", "label": "Minimum"},
    ],
}


def mock_transport(overrides=None, result=None):
    calls = []
    row = {
        "id": JOB,
        "agent": AGENT,
        "data_classification": "LOCAL_ONLY",
        "allow_cloud": 0,
        "external_execution": 0,
        "max_cost_usd": 0,
        "response_format": "strict_json",
        "status": "completed",
        "result": json.dumps(SPEC) if result is None else result,
        "provider": "ollama-fast",
        "attempts": 1,
        "started_at": "2026-12-08T00:00:00+00:00",
        "completed_at": "2026-12-08T00:00:01+00:00",
        "error": None,
    }
    row.update(overrides or {})

    def call(method, path, body):
        calls.append((method, path))
        if method == "POST":
            assert path == "/api/agents/dispatch"
            assert body == request_body()
            return {"capability": CAPABILITY, "agent_path": [AGENT], "correlation_id": TASK, "job": row}
        assert path == "/api/compute-queue/jobs/" + JOB
        assert body is None
        return row

    return call, calls


class InventoryCanaryTests(unittest.TestCase):
    def test_validated_spec_is_not_a_live_execution_claim(self):
        call, calls = mock_transport()
        receipt = observe(call)
        self.assertEqual(receipt["state"], "SPEC_VALIDATED")
        self.assertEqual(receipt["classification"], "OWNER_SYNTHETIC_REQUIREMENTS_CANARY_NOT_CERTIFICATION")
        self.assertEqual(receipt["task_id"], TASK)
        self.assertEqual(len(receipt["spec_sha256"]), 64)
        self.assertNotIn("result", receipt)
        self.assertEqual([method for method, _ in calls], ["POST", "GET"])

    def test_rejects_invalid_job_policy_or_execution_evidence(self):
        for override in (
            {"agent": "a17"},
            {"allow_cloud": 1},
            {"max_cost_usd": 1},
            {"external_execution": 1},
            {"response_format": "text"},
            {"provider": "unverified-cloud"},
            {"attempts": 2},
            {"completed_at": None},
        ):
            with self.subTest(override=override):
                call, _ = mock_transport(override)
                with self.assertRaises(ValueError):
                    observe(call)

    def test_invalid_specs_and_duplicate_keys_are_rejected(self):
        for extra in ({"commands": ["run"]}, {"version": True}, {"title": "Wrong project"}):
            with self.assertRaises(ValueError):
                validate_spec({**SPEC, **extra})
        invalid = copy.deepcopy(SPEC)
        invalid["fields"][0]["command"] = "run"
        with self.assertRaises(ValueError):
            validate_spec(invalid)
        call, _ = mock_transport(result='{"version":1,"version":1}')
        with self.assertRaises(ValueError):
            observe(call)

    def test_terminal_failure_does_not_resubmit(self):
        call, calls = mock_transport({"status": "failed"})
        self.assertEqual(observe(call)["state"], "INCOMPLETE")
        self.assertEqual([method for method, _ in calls], ["POST", "GET"])
