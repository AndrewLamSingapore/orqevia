"""Synthetic PRI-002 contract tests; not live release evidence."""

from copy import deepcopy
from datetime import datetime, timezone
import unittest

from scripts.portfolio_release_qualification import evaluate


class TestPortfolioReleaseQualification(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 10, tzinfo=timezone.utc)
        self.stamp = self.now.isoformat()
        self.inventory = {"owner/app": "app", "owner/library": None}
        self.candidate = {
            "repository": "owner/app",
            "target": "app",
            "source_sha": "a" * 40,
            "artifact_sha256": "b" * 64,
            "deployed_artifact_sha256": "c" * 64,
            "observed_at": self.stamp,
            "required_checks": ["CI"],
            "checks": {
                "CI": {
                    "source_sha": "a" * 40,
                    "conclusion": "success",
                    "completed_at": self.stamp,
                    "observed_at": self.stamp,
                }
            },
            "quota": {
                "target": "app",
                "remaining": 1,
                "incremental_cost_minor": 0,
                "restricted": False,
                "observed_at": self.stamp,
            },
        }
        for name in ("review", "build", "security", "functional", "public_claims", "assessment", "canary", "recovery"):
            self.candidate[name] = {
                "source_sha": "a" * 40,
                "result": "pass",
                "evidence_sha256": "d" * 64,
                "observed_at": self.stamp,
            }
        for gate in ("canary", "recovery"):
            self.candidate[gate].update(artifact_sha256=self.candidate["artifact_sha256"], environment="isolated")
        self.candidate["recovery"].update(recovery_artifact_sha256=self.candidate["deployed_artifact_sha256"], data_compatible=True)

    def receipt(self, candidate=None, observed=None):
        return evaluate(
            self.inventory,
            self.inventory if observed is None else observed,
            self.candidate if candidate is None else candidate,
            now=self.now,
            required_checks_by_repository={name: ["CI"] for name in self.inventory},
        )

    def test_review_never_authorizes_publication(self):
        receipt = self.receipt()
        self.assertEqual(receipt["decision"], "REVIEW_READY")
        self.assertFalse(receipt["publication_authorized"])
        self.assertEqual(receipt, self.receipt())

    def test_identical_artifact(self):
        self.candidate["deployed_artifact_sha256"] = "b" * 64
        self.candidate["recovery"]["recovery_artifact_sha256"] = "b" * 64
        self.assertEqual(self.receipt()["decision"], "NO_DEPLOY_IDENTICAL_ARTIFACT")

    def test_inventory_drift(self):
        for observed in ({}, {"owner/app": "app"}, {**self.inventory, "owner/new": None}):
            self.assertEqual(self.receipt(observed=observed)["decision"], "HOLD")

    def test_missing_and_malformed_fields(self):
        for field in self.candidate:
            with self.subTest(field=field):
                broken = deepcopy(self.candidate)
                del broken[field]
                self.assertEqual(self.receipt(broken)["decision"], "HOLD")

    def test_ci_fail_pending_wrong_sha_and_stale(self):
        for field, value in (
            ("conclusion", "failure"),
            ("conclusion", "pending"),
            ("source_sha", "e" * 40),
            ("observed_at", "2026-12-09T00:00:00Z"),
        ):
            broken = deepcopy(self.candidate)
            broken["checks"]["CI"][field] = value
            self.assertEqual(self.receipt(broken)["decision"], "HOLD")

    def test_quota_restrictions(self):
        for field, value in (
            ("remaining", 0),
            ("remaining", True),
            ("incremental_cost_minor", 1),
            ("restricted", True),
            ("restricted", None),
        ):
            broken = deepcopy(self.candidate)
            broken["quota"][field] = value
            self.assertEqual(self.receipt(broken)["decision"], "HOLD")

    def test_wrong_target_and_missing_checks(self):
        for field, value in (
            ("target", "another"),
            ("required_checks", []),
            ("checks", {}),
            ("checks", {"unexpected": {}}),
        ):
            broken = deepcopy(self.candidate)
            broken[field] = value
            self.assertEqual(self.receipt(broken)["decision"], "HOLD")

    def test_no_deploy_does_not_override_missing_gate(self):
        self.candidate["deployed_artifact_sha256"] = "b" * 64
        del self.candidate["security"]
        self.assertEqual(self.receipt()["decision"], "HOLD")

    def test_candidate_cannot_reduce_required_check_policy(self):
        receipt = evaluate(self.inventory, self.inventory, self.candidate, now=self.now,
                           required_checks_by_repository={"owner/app": ["CI", "security"]})
        self.assertIn("required_check_policy_unqualified", receipt["reasons"])
        self.assertEqual(receipt["decision"], "HOLD")
        self.assertEqual(evaluate(self.inventory, self.inventory, self.candidate, now=self.now)["decision"], "HOLD")

    def test_canary_and_recovery_must_bind_exact_artifacts(self):
        for gate, field, value in (
            ("canary", "artifact_sha256", "f" * 64),
            ("canary", "environment", "live"),
            ("canary", "result", "unknown"),
            ("recovery", "artifact_sha256", "f" * 64),
            ("recovery", "recovery_artifact_sha256", "f" * 64),
            ("recovery", "data_compatible", False),
            ("assessment", "result", "fail"),
        ):
            with self.subTest(gate=gate, field=field):
                broken = deepcopy(self.candidate)
                broken[gate][field] = value
                self.assertEqual(self.receipt(broken)["decision"], "HOLD")

    def test_evidence_binding_changes_with_underlying_receipt(self):
        first = self.receipt()
        self.assertIsNotNone(first["evidence_binding_sha256"])
        other = deepcopy(self.candidate)
        other["canary"]["evidence_sha256"] = "e" * 64
        second = self.receipt(other)
        self.assertEqual(second["decision"], "REVIEW_READY")
        self.assertNotEqual(first["evidence_binding_sha256"], second["evidence_binding_sha256"])
        self.assertNotEqual(first["receipt_sha256"], second["receipt_sha256"])
        self.assertFalse(second["publication_authorized"])

    def test_original_check_completion_is_required(self):
        for completed in (None, "2026-12-09T23:00:00Z", "2026-12-10T00:00:01Z",
                          "2026-12-10T00:00:00"):
            broken = deepcopy(self.candidate)
            broken["checks"]["CI"]["completed_at"] = completed
            self.assertEqual(self.receipt(broken)["decision"], "HOLD")
        broken = deepcopy(self.candidate)
        broken["checks"]["CI"]["observed_at"] = "2026-12-09T23:59:00Z"
        self.assertEqual(self.receipt(broken)["decision"], "HOLD")


if __name__ == "__main__":
    unittest.main()
