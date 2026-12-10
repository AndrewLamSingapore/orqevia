"""Regression tests for read-only collective certification source coverage."""

import unittest
from unittest.mock import patch

from app.agent_cert_coverage import _source_status, certification_coverage


class CollectiveCertificationCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = certification_coverage()

    def test_all_owned_responsibilities_are_accounted_for(self):
        report = self.report
        self.assertEqual(report["agent_count"], 21)
        self.assertEqual(report["responsibility_count"], 29)
        self.assertEqual(report["required_cases_per_responsibility"], 74)
        self.assertEqual(report["required_case_slots"], 2146)
        self.assertEqual(sum(report["source_coverage"].values()), report["required_case_slots"])

    def test_each_responsibility_has_distinct_normal_case(self):
        for row in self.report["rows"]:
            with self.subTest(capability=row["capability_id"]):
                self.assertIn("role:normal", row["cases"]["exact_synthetic_oracle"])

    def test_initialization_is_event_not_model_quality(self):
        for row in self.report["rows"]:
            self.assertIn("baseline:initialization", row["cases"]["original_runtime_event"])

    def test_a19_original_artifact_review_not_counted_as_model_oracle(self):
        self.assertEqual(_source_status("a19", "responsibility.a19", "general:review"), "original_runtime_event")

    def test_authority_events_have_distinct_review_contract(self):
        for case in ("authority:complete", "unauthorized_rejection:authorized"):
            with self.subTest(case=case):
                self.assertEqual(_source_status("a19", "responsibility.a19", case), "original_runtime_event")

    def test_event_cost_boolean_is_not_numeric_zero(self):
        from app.agent_cert_role_review import canonical_case_spec

        spec = canonical_case_spec("a19", "responsibility.a19", "general:review")
        spec["request"]["max_cost_usd"] = False
        with patch("app.agent_cert_coverage.canonical_case_spec", return_value=spec):
            self.assertEqual(
                _source_status("a19", "responsibility.a19", "general:review"), "source_contract_invalid"
            )

    def test_authority_event_cannot_claim_guard_denial(self):
        from app.agent_cert_role_review import canonical_case_spec

        spec = canonical_case_spec("a19", "responsibility.a19", "authority:complete")
        spec["consequential_guard_denial_proven"] = True
        with patch("app.agent_cert_coverage.canonical_case_spec", return_value=spec):
            self.assertEqual(
                _source_status("a19", "responsibility.a19", "authority:complete"), "source_contract_invalid"
            )

    def test_generic_prompts_not_counted_as_exact_oracles(self):
        self.assertEqual(
            _source_status("a01", "responsibility.a01", "role:difficult"),
            "additional_qualification_required",
        )

    def test_mismatched_canonical_spec_is_not_ready(self):
        with patch("app.agent_cert_coverage.canonical_case_spec", return_value={}):
            self.assertEqual(_source_status("a01", "responsibility.a01", "role:normal"), "source_contract_invalid")

    def test_source_coverage_never_grants_certification_or_authority(self):
        self.assertFalse(self.report["runtime_execution_verified"])
        self.assertFalse(self.report["independent_attestation_verified"])
        self.assertFalse(self.report["grants_authority"])
        self.assertEqual(self.report["certification_status"], "NOT_ASSESSED")


if __name__ == "__main__":
    unittest.main()
