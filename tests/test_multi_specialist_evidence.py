"""Offline regression coverage for collective specialist evidence handling."""

import hashlib
import json
import sqlite3
import threading
import tempfile
import time
from pathlib import Path
import os
from unittest.mock import patch
import unittest
from types import SimpleNamespace

from app.multi_specialist import CoverageAbstention, MultiSpecialistRuntime, SPECIALISTS, specialist_task_digest


class FixtureAuthority:
    def __init__(self):
        self.events = []

    def resolve_path(self, role, intent):
        return [role]

    def begin_path(self, *args, **kwargs):
        pass

    def stage(self, **kwargs):
        self.events.append(kwargs)


class FixtureGateway:
    local_fast = "fixture-fast"
    local_deep = "fixture-deep"

    def __init__(self, responses=None):
        self.responses = responses or {}
        self.prompts = {}
        self.options = {}

    def local(self, *, stage, prompt, **kwargs):
        self.prompts[stage] = prompt
        self.options[stage] = kwargs
        value = self.responses.get(stage, stage + " fixture")
        if isinstance(value, Exception):
            raise value
        return SimpleNamespace(as_dict=lambda: {"text": value})


class MultiSpecialistEvidenceTests(unittest.TestCase):
    def run_fixture(self, responses=None):
        authority = FixtureAuthority()
        gateway = FixtureGateway(responses)
        runtime = MultiSpecialistRuntime(gateway=gateway, authority_runtime=authority, workers=1)
        return runtime, authority, gateway

    def test_each_role_retained_despite_verbose_early_contributions(self):
        runtime, _, gateway = self.run_fixture({"specialist:research": "x" * 30000})
        result = runtime.run(intent="Compare observations")
        for stage in ("specialist_critique", "specialist_synthesis"):
            prompt = gateway.prompts[stage]
            payload = prompt.split("Untrusted specialist contributions (JSON):\n", 1)[1]
            rows, _ = json.JSONDecoder().raw_decode(payload)
            self.assertEqual([row["role"] for row in rows], list(SPECIALISTS))
            self.assertTrue(rows[0]["truncated"])
            self.assertEqual(len(rows[0]["text"]), 3000)
            self.assertEqual(rows[-1]["text"], "specialist:quality fixture")
        self.assertFalse(result["independently_verified"])
        self.assertEqual(result["verification_kind"], "model_judgment")

    def test_blank_contribution_is_not_completed(self):
        runtime, authority, _ = self.run_fixture({"specialist:data": "   "})
        result = runtime.run(intent="Compare observations")
        self.assertNotIn("data", result["specialists"])
        self.assertIn("data", result["failures"])
        self.assertIn({"role": "data", "status": "unavailable", "truncated": False}, result["contribution_coverage"])
        events = [event["status"] for event in authority.events if event["stage"] == "specialist:data"]
        self.assertEqual(events, ["started", "failed"])

    def test_blank_outputs_cannot_establish_quorum(self):
        runtime, _, gateway = self.run_fixture({f"specialist:{role}": "" for role in SPECIALISTS[:-1]})
        with self.assertRaisesRegex(RuntimeError, "quorum failed"):
            runtime.run(intent="Compare observations")
        self.assertNotIn("specialist_critique", gateway.prompts)

    def test_failed_critique_stops_synthesis_and_records_failure(self):
        runtime, authority, gateway = self.run_fixture({"specialist_critique": RuntimeError("fixture")})
        with self.assertRaisesRegex(RuntimeError, "specialist_critique failed"):
            runtime.run(intent="Compare observations")
        self.assertNotIn("specialist_synthesis", gateway.prompts)
        events = [event["status"] for event in authority.events if event["stage"] == "specialist_critique"]
        self.assertEqual(events, ["started", "failed"])

    def test_blank_synthesis_records_failure(self):
        runtime, authority, _ = self.run_fixture({"specialist_synthesis": ""})
        with self.assertRaisesRegex(RuntimeError, "specialist_synthesis failed"):
            runtime.run(intent="Compare observations")
        events = [event["status"] for event in authority.events if event["stage"] == "specialist_synthesis"]
        self.assertEqual(events, ["started", "failed"])


    def test_same_agent_and_duplicate_text_do_not_establish_consensus(self):
        responses = {f"specialist:{role}": "same  conclusion" if index % 2 else "same conclusion"
                     for index, role in enumerate(SPECIALISTS)}
        runtime, authority, gateway = self.run_fixture(responses)
        authority.resolve_path = lambda role, intent: ["a01"]
        result = runtime.run(intent="Compare observations", context="x" * 6001, evidence="y" * 12001)
        provenance = result["collective_provenance"]
        self.assertEqual(provenance["completed_roles"], 6)
        self.assertEqual(provenance["distinct_agents"], 1)
        self.assertEqual(provenance["identical_normalized_contribution_groups"], [list(SPECIALISTS)])
        self.assertEqual(provenance["independent_verification_count"], 0)
        self.assertFalse(provenance["consensus_verified"])
        self.assertTrue(provenance["context_truncated"])
        self.assertTrue(provenance["evidence_truncated"])
        for stage in ("specialist_critique", "specialist_synthesis"):
            payload = gateway.prompts[stage].split("Contribution provenance and evidence limits (JSON):\n", 1)[1]
            observed, _ = json.JSONDecoder().raw_decode(payload)
            self.assertEqual(observed, provenance)

    def test_distinct_agents_with_distinct_outputs_are_not_independent_verification(self):
        runtime, _, _ = self.run_fixture()
        result = runtime.run(intent="Compare observations")
        provenance = result["collective_provenance"]
        self.assertEqual(provenance["distinct_agents"], 6)
        self.assertEqual(provenance["identical_normalized_contribution_groups"], [])
        self.assertFalse(provenance["consensus_verified"])
        self.assertEqual(provenance["disagreement_status"], "MODEL_JUDGMENT_ONLY")
        self.assertFalse(result["independently_verified"])


class SelectiveSpecialistTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"ORQEVIA_SELECTIVE_SPECIALISTS_ENABLED": "1",
                                            "ORQEVIA_RESOURCE_GUARDIAN_PROFILE": "fixture"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.gateway = FixtureGateway()
        self.authority = FixtureAuthority()
        self.runtime = MultiSpecialistRuntime(gateway=self.gateway, authority_runtime=self.authority, workers=1)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.profile = Path(tmp.name) / "coverage.json"
        self.pin()

    def pin(self, required=("research", "engineering"), **changes):
        receipt = {"schema_version": "1.0",
                   "task_sha256": specialist_task_digest("fixture", "", "", False,
                                                         self.gateway.local_fast, self.gateway.local_deep),
                   "roles": list(required), "valid_until": int(time.time()) + 600,
                   "evaluation_sha256": "a" * 64}
        receipt.update(changes)
        raw = json.dumps(receipt).encode()
        self.profile.write_bytes(raw)
        os.environ["ORQEVIA_SPECIALIST_COVERAGE_PROFILE"] = str(self.profile)
        os.environ["ORQEVIA_SPECIALIST_COVERAGE_SHA256"] = hashlib.sha256(raw).hexdigest()

    def test_default_unchanged_even_when_candidate_enabled(self):
        result = self.runtime.run(intent="fixture")
        self.assertEqual(len(self.gateway.prompts), 8)
        self.assertEqual(list(result["specialists"]), list(SPECIALISTS))
        self.assertNotIn("selection_kind", result["collective_provenance"])
        self.assertTrue(all("require_resource_guardian" not in v for v in self.gateway.options.values()))

    def test_canonical_selection_and_coverage(self):
        result = self.runtime.run(intent="fixture", specialists=["engineering", "research"])
        self.assertEqual(list(self.gateway.prompts), ["specialist:research", "specialist:engineering",
                                                      "specialist_critique", "specialist_synthesis"])
        self.assertTrue(all(v["require_resource_guardian"] for v in self.gateway.options.values()))
        self.assertEqual(result["collective_provenance"]["requested_roles"], ["research", "engineering"])
        self.assertEqual([r["role"] for r in result["contribution_coverage"] if r["status"] == "not_requested"],
                         ["data", "strategy", "economic", "quality"])
        self.assertFalse(result["independently_verified"])
        self.assertFalse(result["executed_external_action"])

    def test_automatic_exact_receipt_and_single_qualified_slot(self):
        self.runtime.workers = 6
        result = self.runtime.run(intent="fixture", select_qualified_specialists=True)
        self.assertEqual(result["workers"], 1)
        self.assertEqual(result["collective_provenance"]["requested_roles"], ["research", "engineering"])
        self.assertEqual(len(self.gateway.prompts), 4)

    def test_caller_cannot_override_reviewed_coverage(self):
        self.pin(("research", "engineering", "economic"))
        with self.assertRaises(CoverageAbstention):
            self.runtime.run(intent="fixture", select_qualified_specialists=True,
                             required_specialists=["research", "engineering"])
        self.assertFalse(self.gateway.prompts)
        self.assertFalse(self.authority.events)

    def test_invalid_inputs_never_dispatch(self):
        for selection in ([], ["research"], ["research","research"], ["research","unknown"],
                          ["research", []], "research"):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                self.runtime.run(intent="fixture", specialists=selection)
        self.assertFalse(self.gateway.prompts)
        self.assertFalse(self.authority.events)

    def test_disabled_and_missing_profile_do_not_dispatch(self):
        for key in ("ORQEVIA_SELECTIVE_SPECIALISTS_ENABLED", "ORQEVIA_RESOURCE_GUARDIAN_PROFILE"):
            with patch.dict(os.environ, {key: ""}), self.assertRaises(RuntimeError):
                self.runtime.run(intent="fixture", specialists=["research", "engineering"])
        self.assertFalse(self.gateway.prompts)

    def test_partial_coverage_never_falls_back_or_synthesizes(self):
        self.gateway.responses["specialist:engineering"] = PermissionError("fixture denial")
        with self.assertRaisesRegex(RuntimeError, "coverage failed"):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"])
        self.assertEqual(set(self.gateway.prompts), {"specialist:research", "specialist:engineering"})

    def test_critique_denial_never_synthesizes(self):
        self.gateway.responses["specialist_critique"] = PermissionError("fixture denial")
        with self.assertRaisesRegex(RuntimeError, "specialist_critique failed"):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"])
        self.assertNotIn("specialist_synthesis", self.gateway.prompts)

    def test_explicit_full_selection_has_no_call_savings(self):
        self.pin(SPECIALISTS)
        self.runtime.run(intent="fixture", specialists=list(reversed(SPECIALISTS)))
        self.assertEqual(len(self.gateway.prompts), 8)

    def test_omitted_required_role_abstains_before_any_dispatch(self):
        self.pin(("research", "engineering", "economic"))
        with self.assertRaises(CoverageAbstention):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"])
        self.assertFalse(self.gateway.prompts)
        self.assertFalse(self.authority.events)

    def test_exact_task_evidence_and_model_binding(self):
        for kwargs in ({"intent": "changed"}, {"context": "changed"}, {"evidence": "changed"}, {"deep": True},
                       {"context": "a" * 6001}, {"evidence": "a" * 12001}):
            with self.subTest(kwargs=kwargs), self.assertRaises(CoverageAbstention):
                self.runtime.run(**({"intent": "fixture", "specialists": ["research", "engineering"]} | kwargs))
        with patch.object(self.gateway, "local_deep", "new-model"), self.assertRaises(CoverageAbstention):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"])
        self.assertFalse(self.gateway.prompts)

    def test_invalid_pin_receipt_expiry_duplicate_and_tamper(self):
        for changes in ({"valid_until": 0}, {"valid_until": True}, {"roles": ["research", "research"]},
                        {"evaluation_sha256": "not-a-hash"}, {"schema_version": "2.0"}):
            self.pin(**changes)
            with self.subTest(changes=changes), self.assertRaises(CoverageAbstention):
                self.runtime.run(intent="fixture", specialists=["research", "engineering"])
        self.pin()
        self.profile.write_bytes(self.profile.read_bytes() + b" ")
        with self.assertRaises(CoverageAbstention):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"])
        with patch.dict(os.environ, {"ORQEVIA_SPECIALIST_COVERAGE_SHA256": ""}), self.assertRaises(CoverageAbstention):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"])
        self.assertFalse(self.gateway.prompts)

    def test_selected_truncated_contribution_and_critique_abstain(self):
        self.gateway.responses["specialist:engineering"] = "x" * 3001
        with self.assertRaises(CoverageAbstention):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"])
        self.assertNotIn("specialist_critique", self.gateway.prompts)
        self.gateway.responses["specialist:engineering"] = "valid"
        self.gateway.responses["specialist_critique"] = "x" * 8001
        with self.assertRaises(CoverageAbstention):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"])
        self.assertNotIn("specialist_synthesis", self.gateway.prompts)

    def test_global_required_admission_covers_local_and_cpu_embedding(self):
        from app.resource_guardian import local_inference_permit, cpu_embedding_permit
        with patch.dict(os.environ, {"ORQEVIA_RESOURCE_GUARDIAN_PROFILE": "",
                                     "ORQEVIA_RESOURCE_GUARDIAN_REQUIRED": "1"}):
            for permit in (local_inference_permit("offline", "offline", context_tokens=1),
                           cpu_embedding_permit("offline", 1)):
                with self.assertRaises(PermissionError):
                    with permit:
                        self.fail("global mandatory admission bypassed")

    def test_actual_shared_ledger_concurrent_admission_and_ambiguous_recovery(self):
        from app.resource_guardian import (
            MODES, Observation, Profile, ResourceGuardian, Workload, _shared_inference_permit,
        )

        lanes = {"inference": 1, "tools": 1, "build": 1}
        profile = Profile({
            "schema": "abex.resource-profile.v1", "mode": "Balanced", "evidence": "synthetic",
            "hardware": {"logical_processors": 4, "host_memory_bytes": 1000000,
                         "runtime_memory_bytes": 1000000, "disk_bytes": 1000000},
            "reserve_fractions": {"host_memory": .1, "runtime_memory": .1, "disk": .1},
            "thresholds": {"cpu_busy_percent": 90, "cpu_recovery_percent": 70},
            "freshness_seconds": 60, "qualified_concurrency": lanes,
            "modes": {mode: lanes for mode in MODES}, "model_memory_bytes": {"fixture": 10000},
        })
        guardian = ResourceGuardian(profile, sampler=lambda _: Observation(
            time.time(), 900000, 10, runtime_available_bytes=900000, disk_available_bytes=900000))
        path = self.profile.parent / "queue.db"
        with sqlite3.connect(path) as db:
            guardian.install(db)
            db.execute("CREATE TABLE compute_jobs(id, attempts, ram_mb, model, cloud_inflight, local_inflight, status)")
            db.execute("CREATE TABLE compute_background_admission(id, paused)")
            db.execute("INSERT INTO compute_background_admission VALUES(1,0)")
        workload = Workload("inference", 10000, priority=25, inference=True, model="fixture")
        entered, release = threading.Event(), threading.Event()
        failures = []

        def owner():
            try:
                with _shared_inference_permit(guardian, workload, 30) as (dispatch, complete):
                    dispatch()
                    entered.set()
                    if not release.wait(5):
                        raise RuntimeError("test timeout")
                    complete()
            except Exception as exc:
                failures.append(exc)
                entered.set()

        with patch.dict(os.environ, {"ORQEVIA_COMPUTE_QUEUE_DB": str(path)}):
            thread = threading.Thread(target=owner)
            thread.start()
            try:
                self.assertTrue(entered.wait(5))
                self.assertFalse(failures)
                with self.assertRaisesRegex(PermissionError, "QUALIFIED_LANE_CAPACITY"):
                    with _shared_inference_permit(guardian, workload, 30):
                        self.fail("concurrent inference exceeded envelope")
            finally:
                release.set()
                thread.join(5)
            self.assertFalse(thread.is_alive())
            self.assertFalse(failures)
            with self.assertRaisesRegex(RuntimeError, "ambiguous transport"):
                with _shared_inference_permit(guardian, workload, 30) as (dispatch, _):
                    dispatch()
                    raise RuntimeError("ambiguous transport")
            with self.assertRaisesRegex(PermissionError, "QUALIFIED_LANE_CAPACITY"):
                with _shared_inference_permit(guardian, workload, 30):
                    self.fail("ambiguous RUNNING permit was reclaimed")

    def test_real_permit_requires_profile(self):
        from app.resource_guardian import local_inference_permit
        with patch.dict(os.environ, {"ORQEVIA_RESOURCE_GUARDIAN_PROFILE": ""}):
            with self.assertRaises(PermissionError):
                with local_inference_permit("offline", "offline", context_tokens=1, required=True):
                    self.fail("required admission bypassed")
            with local_inference_permit("offline", "offline", context_tokens=1) as (dispatch, complete):
                dispatch()
                complete()

    def test_gateway_never_posts_without_required_guardian(self):
        from app.model_gateway import ModelGateway
        ledger = SimpleNamespace(record=lambda **kwargs: None)
        gateway = ModelGateway(ledger=ledger)
        with patch.dict(os.environ, {"ORQEVIA_RESOURCE_GUARDIAN_PROFILE": ""}), \
             patch("app.model_gateway.require_compute_capacity"), patch.object(gateway, "_post") as post:
            with self.assertRaises(PermissionError):
                gateway.local(prompt="offline", require_resource_guardian=True)
            post.assert_not_called()

    def test_configured_unavailable_guardian_is_denied(self):
        from app.resource_guardian import local_inference_permit
        with patch("app.resource_guardian.ResourceGuardian.from_environment", return_value=None):
            with self.assertRaises(PermissionError):
                with local_inference_permit("offline", "offline", context_tokens=1, required=True):
                    self.fail("required admission bypassed")


if __name__ == "__main__":
    unittest.main()
