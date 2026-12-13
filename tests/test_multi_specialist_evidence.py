"""Offline regression coverage for collective specialist evidence handling."""

import json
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

    def local(self, *, stage, prompt, **kwargs):
        self.prompts[stage] = prompt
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


if __name__ == "__main__":
    unittest.main()
