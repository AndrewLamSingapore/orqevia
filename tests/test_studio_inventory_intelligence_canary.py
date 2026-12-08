"""Offline contract tests for the owner-only inventory requirements canary."""

import copy
import json
import os
import tempfile
import uuid
from pathlib import Path

import unittest

from scripts.studio_inventory_intelligence_canary import (
    AGENT,
    CAPABILITY,
    observe,
    request_body,
    schema_digest,
    sha,
    validate_spec,
)
from scripts.studio_inventory_mission import mission
from scripts.studio_inventory_operator_guard import guarded_mission
from app.artifact_factory import ArtifactFactory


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


def bind_request(row, body):
    prompt = body["objective"]
    row.update(
        prompt=prompt,
        classification="R0",
        max_retries=0,
        actual_cost_usd=0,
        preferred_provider="ollama-fast",
        model="synthetic-model",
        created_at="2026-12-08T00:00:00+00:00",
        response_schema_order="canonical",
        response_schema=json.dumps(body["response_schema"]),
        inference_receipt=json.dumps(
            {
                "schema": "orqevia.local-inference-request.v1",
                "model": "synthetic-model",
                "prompt_sha256": sha(prompt.encode()),
                "response_schema_sha256": schema_digest(body["response_schema"]),
                "response_format": "strict_json",
                "message_roles": ["system", "user"],
                "request_payload_sha256": "a" * 64,
            }
        ),
    )


def mock_transport(overrides=None, result=None, read_overrides=None):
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
            assert body["capability"] == request_body()["capability"]
            bind_request(row, body)
            row.update(overrides or {})
            return {"capability": CAPABILITY, "agent_path": [AGENT], "correlation_id": TASK, "job": dict(row)}
        assert path == "/api/compute-queue/jobs/" + JOB
        assert body is None
        return {**row, **(read_overrides or {})}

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
        self.assertNotIn("prompt", receipt)
        self.assertEqual(receipt["model"], "synthetic-model")
        self.assertEqual(receipt["provider"], "ollama-fast")
        self.assertEqual(receipt["actual_cost_usd"], 0)
        self.assertEqual(receipt["attempts"], 1)
        self.assertEqual(receipt["created_at"], "2026-12-08T00:00:00+00:00")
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
            {"completed_at": "2025-12-08T00:00:00+00:00"},
            {"inference_receipt": None},
            {"response_schema": "{}"},
            {"actual_cost_usd": 1},
            {"max_retries": 1},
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

    def test_replayed_or_changed_prompt_is_rejected(self):
        for override in ({"prompt": "stale prompt"}, {"inference_receipt": "{}"}):
            call, _ = mock_transport(read_overrides=override)
            with self.assertRaises(ValueError):
                observe(call)

    def test_timeout_does_not_resubmit(self):
        call, calls = mock_transport({"status": "running"})
        ticks = iter([0, 0, 0, 10])
        self.assertEqual(
            observe(call, timeout=1, clock=lambda: next(ticks), sleep=lambda _: None)["state"], "INCOMPLETE"
        )
        self.assertEqual([method for method, _ in calls], ["POST", "GET"])

    def test_terminal_failure_does_not_resubmit(self):
        call, calls = mock_transport({"status": "failed"})
        self.assertEqual(observe(call)["state"], "INCOMPLETE")
        self.assertEqual([method for method, _ in calls], ["POST", "GET"])


@unittest.skipUnless(os.getenv("ORQEVIA_TEST_COMPILER_CHECKOUT"), "pinned compiler checkout not configured")
class InventoryMissionTests(unittest.TestCase):
    def run_mission(self, overrides=None):
        calls = []
        rows = {}
        answers = {
            "a02": SPEC,
            "a18": {"items": 3, "units_on_hand": 15, "low_stock": 2},
            "a17": {"comparison": "<=", "reason": "Equal quantities must count as low stock."},
            "a26": {"accept": True, "reason": "Metrics and before/after hashes agree."},
        }
        answers.update(overrides or {})

        def call(method, path, body):
            if method == "POST":
                self.assertEqual(path, "/api/agents/dispatch")
                agent = body["capability"].split(".")[1]
                calls.append(agent)
                self.assertEqual(body["data_classification"], "LOCAL_ONLY")
                self.assertEqual(body["max_cost_usd"], 0)
                self.assertEqual(body["response_format"], "strict_json")
                job_id = str(uuid.uuid4())
                row = {
                    "id": job_id,
                    "agent": agent,
                    "data_classification": "LOCAL_ONLY",
                    "allow_cloud": 0,
                    "external_execution": 0,
                    "max_cost_usd": 0,
                    "response_format": "strict_json",
                    "status": "completed",
                    "result": json.dumps(answers[agent]),
                    "provider": "ollama-fast",
                    "attempts": 1,
                    "started_at": "2026-12-08T00:00:00+00:00",
                    "completed_at": "2026-12-08T00:00:01+00:00",
                    "error": None,
                }
                bind_request(row, body)
                rows[job_id] = row
                return {
                    "capability": body["capability"],
                    "agent_path": [agent],
                    "correlation_id": str(uuid.uuid4()),
                    "job": row,
                }
            self.assertEqual(method, "GET")
            self.assertIsNone(body)
            return rows[path.rsplit("/", 1)[1]]

        result = mission(call, Path(os.environ["ORQEVIA_TEST_COMPILER_CHECKOUT"]))
        return result, calls

    def test_full_mock_dispatch_with_real_pinned_compiler(self):
        result, calls = self.run_mission()
        self.assertEqual(result["state"], "BOUNDED_MISSION_OBSERVED", result)
        self.assertEqual(calls, ["a02", "a18", "a17", "a26"])
        self.assertEqual(result["construction"]["baseline_sha256"], result["repair"]["repaired_sha256"])
        self.assertEqual(result["repair"]["retest_metrics"]["low_stock"], 2)
        self.assertTrue(result["repair"]["data_unchanged"])
        for stage in result["stages"]:
            self.assertEqual(stage["model"], "synthetic-model")
            self.assertEqual(stage["actual_cost_usd"], 0)
            self.assertEqual(stage["attempts"], 1)
            self.assertNotIn("result", stage)

    def test_rejected_repair_stops_before_mutation_or_review(self):
        result, calls = self.run_mission({"a17": {"comparison": ">", "reason": "Invalid."}})
        self.assertEqual(result["state"], "INCOMPLETE")
        self.assertEqual(calls, ["a02", "a18", "a17"])
        self.assertNotIn("repair", result)

    def test_failed_review_does_not_promote(self):
        result, calls = self.run_mission({"a26": {"accept": False, "reason": "Not accepted."}})
        self.assertEqual(result["state"], "INCOMPLETE")
        self.assertEqual(calls, ["a02", "a18", "a17", "a26"])
        self.assertEqual(result["reason"], "independent_review_incomplete_or_rejected")


@unittest.skipUnless(os.name == "posix", "durable POSIX journal required")
class OperatorGuardTests(unittest.TestCase):
    def exercise(self, revision_after=None, bad_artifact=False):
        expected = "a" * 40
        calls = []

        def call(method, path, body):
            calls.append("revision")
            self.assertEqual(method, "POST")
            self.assertEqual(path, "/api/agents/dispatch")
            self.assertEqual(body["deterministic_operation"], "sha256")
            revision = expected if len(calls) == 1 else revision_after or expected
            task_id = str(uuid.uuid4())
            artifact = factory.create(
                kind="json",
                content=json.dumps(sha(body["context"].encode("utf-8"))),
                task_id=task_id,
                creator="a19",
                provenance="Synthetic test; zero model calls",
                runtime_revision=revision,
            )
            if bad_artifact and len(calls) > 1:
                artifact["sha256"] = "0" * 64
            return {
                "state": "COMPLETED",
                "model_calls": 0,
                "execution_model": "DETERMINISTIC",
                "agent_id": "a19",
                "capability": "responsibility.a19",
                "runtime_source_revision": revision,
                "task_id": task_id,
                "artifact": artifact,
            }

        def run(call, checkout):
            calls.append("mission")
            return {"state": "BOUNDED_MISSION_OBSERVED"}

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            factory = ArtifactFactory(root / "artifacts")
            mission_id = str(uuid.uuid4())
            receipt = guarded_mission(call, root, mission_id, expected, root, run)
            self.assertTrue((root / mission_id / "reservation.json").exists())
            self.assertTrue((root / mission_id / "receipt.json").exists())
            self.assertEqual(json.loads((root / mission_id / "receipt.json").read_text()), receipt)
            with self.assertRaises(FileExistsError):
                guarded_mission(call, root, mission_id, expected, root, run)
            self.assertEqual(calls, ["revision", "mission", "revision"])
            return receipt

    def test_duplicate_reservation_denies_second_dispatch(self):
        self.assertEqual(self.exercise()["state"], "BOUNDED_MISSION_OBSERVED")

    def test_changed_runtime_revision_prevents_success(self):
        self.assertEqual(self.exercise("b" * 40)["state"], "INCOMPLETE")

    def test_mismatched_runtime_artifact_prevents_success(self):
        self.assertEqual(self.exercise(bad_artifact=True)["state"], "INCOMPLETE")
