"""Synthetic release planning contracts, not operational evidence."""

from copy import deepcopy
from datetime import datetime, timezone
import unittest

from scripts.portfolio_release_planning import plan


class TestPortfolioReleasePlanning(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 10, tzinfo=timezone.utc)
        self.inventory = {"owner/a": "a", "owner/b": "b"}
        self.a = self.candidate("a")
        self.b = self.candidate("b")

    def candidate(self, name):
        stamp = self.now.isoformat()
        source = "a" * 40
        candidate = {
            "repository": "owner/" + name,
            "target": name,
            "source_sha": source,
            "artifact_sha256": "b" * 64,
            "deployed_artifact_sha256": "c" * 64,
            "observed_at": stamp,
            "required_checks": ["CI"],
            "checks": {
                "CI": {
                    "source_sha": source,
                    "conclusion": "success",
                    "completed_at": stamp,
                    "observed_at": stamp,
                }
            },
            "quota": {
                "target": name,
                "remaining": 1,
                "incremental_cost_minor": 0,
                "restricted": False,
                "observed_at": stamp,
            },
        }
        for key in ("review", "build", "security", "functional", "public_claims", "assessment", "canary", "recovery"):
            candidate[key] = {
                "source_sha": source,
                "result": "pass",
                "evidence_sha256": "d" * 64,
                "observed_at": stamp,
            }
        for gate in ("canary", "recovery"):
            candidate[gate].update(artifact_sha256=candidate["artifact_sha256"], environment="isolated")
        candidate["recovery"].update(recovery_artifact_sha256=candidate["deployed_artifact_sha256"], data_compatible=True)
        return candidate

    def run_plan(self, rows, observed=None):
        return plan(
            self.inventory,
            self.inventory if observed is None else observed,
            rows,
            now=self.now,
            required_checks_by_repository={name: ["CI"] for name in self.inventory},
        )

    def test_serializes_and_is_order_independent(self):
        result = self.run_plan([self.b, self.a])
        self.assertEqual(result, self.run_plan([self.a, self.b]))
        self.assertEqual(result["review_candidate"]["repository"], "owner/a")
        self.assertEqual(len(result["deferred"]), 1)
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["quota_reserved"])

    def test_deduplicates(self):
        result = self.run_plan([self.a, deepcopy(self.a)])
        self.assertEqual(result["review_candidate"]["repository"], "owner/a")
        self.assertEqual(result["deferred"], [])

    def test_conflicting_artifacts_hold_target(self):
        other = deepcopy(self.a)
        other["artifact_sha256"] = "e" * 64
        for gate in ("canary", "recovery"):
            other[gate]["artifact_sha256"] = other["artifact_sha256"]
        result = self.run_plan([self.a, other, self.b])
        self.assertEqual(result["conflicting_repositories"], ["owner/a"])
        self.assertEqual(result["review_candidate"]["repository"], "owner/b")

    def test_bad_observation_holds_same_repository(self):
        other = deepcopy(self.a)
        del other["security"]
        result = self.run_plan([self.a, other])
        self.assertIsNone(result["review_candidate"])
        self.assertEqual(result["conflicting_repositories"], ["owner/a"])

    def test_identical_artifact_no_review(self):
        self.a["deployed_artifact_sha256"] = self.a["artifact_sha256"]
        self.a["recovery"]["recovery_artifact_sha256"] = self.a["artifact_sha256"]
        result = self.run_plan([self.a])
        self.assertIsNone(result["review_candidate"])
        self.assertEqual(len(result["identical"]), 1)

    def test_inventory_drift_and_quota_hold(self):
        self.assertIsNone(self.run_plan([self.a], observed={})["review_candidate"])
        self.a["quota"]["restricted"] = True
        self.assertIsNone(self.run_plan([self.a])["review_candidate"])

    def test_batch_bound(self):
        with self.assertRaises(ValueError):
            self.run_plan([self.a] * 101)

    def test_conflicting_evidence_for_same_artifact_holds(self):
        other = deepcopy(self.a)
        other["canary"]["evidence_sha256"] = "e" * 64
        result = self.run_plan([self.a, other])
        self.assertEqual(result, self.run_plan([other, self.a]))
        self.assertIsNone(result["review_candidate"])
        self.assertEqual(result["conflicting_repositories"], ["owner/a"])


if __name__ == "__main__":
    unittest.main()
