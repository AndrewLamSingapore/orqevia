"""Offline regression coverage for collective specialist evidence handling."""

import json
import os
from unittest.mock import patch
import unittest
from types import SimpleNamespace

from app.multi_specialist import MultiSpecialistRuntime, SPECIALISTS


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

    def test_default_unchanged_even_when_candidate_enabled(self):
        result = self.runtime.run(intent="fixture")
        self.assertEqual(len(self.gateway.prompts), 8)
        self.assertEqual(list(result["specialists"]), list(SPECIALISTS))
        self.assertNotIn("selection_kind", result["collective_provenance"])
        self.assertTrue(all("require_resource_guardian" not in v for v in self.gateway.options.values()))

    def test_canonical_selection_and_coverage(self):
        result = self.runtime.run(intent="fixture", specialists=["engineering", "research"], required_specialists=["research", "engineering"])
        self.assertEqual(list(self.gateway.prompts), ["specialist:research", "specialist:engineering",
                                                      "specialist_critique", "specialist_synthesis"])
        self.assertTrue(all(v["require_resource_guardian"] for v in self.gateway.options.values()))
        self.assertEqual(result["collective_provenance"]["requested_roles"], ["research", "engineering"])
        self.assertEqual([r["role"] for r in result["contribution_coverage"] if r["status"] == "not_requested"],
                         ["data", "strategy", "economic", "quality"])
        self.assertFalse(result["independently_verified"])
        self.assertFalse(result["executed_external_action"])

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
                self.runtime.run(intent="fixture", specialists=["research", "engineering"], required_specialists=["research", "engineering"])
        self.assertFalse(self.gateway.prompts)

    def test_partial_coverage_never_falls_back_or_synthesizes(self):
        self.gateway.responses["specialist:engineering"] = PermissionError("fixture denial")
        with self.assertRaisesRegex(RuntimeError, "coverage failed"):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"], required_specialists=["research", "engineering"])
        self.assertEqual(set(self.gateway.prompts), {"specialist:research", "specialist:engineering"})

    def test_critique_denial_never_synthesizes(self):
        self.gateway.responses["specialist_critique"] = PermissionError("fixture denial")
        with self.assertRaisesRegex(RuntimeError, "specialist_critique failed"):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"], required_specialists=["research", "engineering"])
        self.assertNotIn("specialist_synthesis", self.gateway.prompts)

    def test_missing_or_omitted_required_role_rejected_before_dispatch(self):
        for required in (None, ["economic"], ["research", "research"], ["unknown"], [[]]):
            with self.subTest(required=required), self.assertRaises(ValueError):
                self.runtime.run(intent="fixture", specialists=["research", "engineering"],
                                 required_specialists=required)
        self.assertFalse(self.gateway.prompts)
        self.assertFalse(self.authority.events)

    def test_contract_cannot_masquerade_as_independent_task_qualification(self):
        result = self.runtime.run(intent="fixture", specialists=["research", "engineering"],
                                  required_specialists=["engineering"])
        provenance = result["collective_provenance"]
        self.assertEqual(provenance["declared_required_roles"], ["engineering"])
        self.assertFalse(provenance["task_coverage_independently_verified"])
        self.assertEqual(provenance["selection_qualification"], "CALLER_DECLARED_ONLY")

    def test_selective_truncated_input_and_contributions_fail_closed(self):
        kwargs = {"specialists": ["research", "engineering"],
                  "required_specialists": ["research", "engineering"]}
        with self.assertRaisesRegex(ValueError, "evidence budget"):
            self.runtime.run(intent="fixture", evidence="x" * 12001, **kwargs)
        self.assertFalse(self.gateway.prompts)
        self.gateway.responses["specialist:research"] = "x" * 3001
        with self.assertRaisesRegex(RuntimeError, "contribution truncated"):
            self.runtime.run(intent="fixture", **kwargs)
        self.assertNotIn("specialist_critique", self.gateway.prompts)
        self.assertNotIn("specialist_synthesis", self.gateway.prompts)

    def test_selective_truncated_critique_denies_synthesis(self):
        self.gateway.responses["specialist_critique"] = "x" * 8001
        with self.assertRaisesRegex(RuntimeError, "critique truncated"):
            self.runtime.run(intent="fixture", specialists=["research", "engineering"],
                             required_specialists=["research", "engineering"])
        self.assertNotIn("specialist_synthesis", self.gateway.prompts)

    def test_required_roles_without_explicit_selection_rejected(self):
        with self.assertRaises(ValueError):
            self.runtime.run(intent="fixture", required_specialists=["research"])
        self.assertFalse(self.gateway.prompts)

    def test_explicit_full_selection_has_no_call_savings(self):
        self.runtime.run(intent="fixture", specialists=list(reversed(SPECIALISTS)))
        self.assertEqual(len(self.gateway.prompts), 8)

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
