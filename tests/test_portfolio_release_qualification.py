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
        for name in ("review", "build", "security", "functional", "public_claims"):
            self.candidate[name] = {
                "source_sha": "a" * 40,
                "result": "pass",
                "evidence_sha256": "d" * 64,
                "observed_at": self.stamp,
            }

    def receipt(self, candidate=None, observed=None):
        return evaluate(
            self.inventory,
            self.inventory if observed is None else observed,
            self.candidate if candidate is None else candidate,
            now=self.now,
        )

    def test_review_never_authorizes_publication(self):
        receipt = self.receipt()
        self.assertEqual(receipt["decision"], "REVIEW_READY")
        self.assertFalse(receipt["publication_authorized"])
        self.assertEqual(receipt, self.receipt())

    def test_identical_artifact(self):
        self.candidate["deployed_artifact_sha256"] = "b" * 64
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


if __name__ == "__main__":
    unittest.main()
