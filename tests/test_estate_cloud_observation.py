"""Synthetic adapter composition tests; never contact external providers."""

import unittest
from unittest.mock import patch

from scripts.estate_cloud_observation import collect
from scripts.portfolio_release_github_evidence import EvidenceUnavailable

REPO = "owner/repo"
PROJECT = "prj_test"
SHA = "a" * 40
STAMP = "2026-12-11T00:00:00+00:00"
MODULE = "scripts.estate_cloud_observation"


class EstateObservationTests(unittest.TestCase):
    def setUp(self):
        self.inventory = {REPO: PROJECT}
        self.source = {
            "repository": REPO,
            "branch": "main",
            "source_sha": SHA,
            "observed_at": STAMP,
            "required_checks_observed": True,
            "reasons": [],
        }
        self.deployed = {
            "repository": REPO,
            "project": PROJECT,
            "source_sha": SHA,
            "deployment": "dpl_test",
            "observed_at": STAMP,
        }
        for name, result in (
            ("github.discover", {"repositories": [{"repository": REPO, "archived": False, "default_branch": "main"}]}),
            ("vercel.discover_projects", {"projects": {PROJECT: "test"}}),
            ("github.observe_branch", self.source),
            ("vercel.observe_production", self.deployed),
        ):
            mock = patch(MODULE + "." + name, return_value=result)
            obj = mock.start()
            self.addCleanup(mock.stop)
            setattr(self, name.replace(".", "_"), obj)

    def collect(self):
        return collect("test-github", "test-vercel", owner="owner", team="team_test", inventory=self.inventory)

    def test_match_is_not_runtime_or_publication_authority(self):
        result = self.collect()
        row = result["repositories"][0]
        self.assertEqual(row["alignment"], "MATCHED")
        self.assertEqual(row["source_observed_at"], STAMP)
        self.assertEqual(row["deployment_observed_at"], STAMP)
        self.assertEqual(row["runtime_status"], "UNVERIFIED")
        for key in ("runtime_verified", "coverage_certified", "publication_authorized", "execution_authorized"):
            self.assertIs(result[key], False)
        self.assertNotIn("test-github", str(result))
        self.assertNotIn("test-vercel", str(result))

    def test_different_revisions_are_not_matched(self):
        self.deployed["source_sha"] = "b" * 40
        self.assertEqual(self.collect()["repositories"][0]["alignment"], "DIFFERENT_REVISIONS")

    def test_missing_pointer_is_not_inferred_from_source(self):
        self.vercel_observe_production.side_effect = EvidenceUnavailable("unavailable")
        result = self.collect()
        self.assertEqual(result["collection_status"], "PARTIAL")
        self.assertIsNone(result["repositories"][0]["deployment"])
        self.assertEqual(result["repositories"][0]["alignment"], "UNAVAILABLE")

    def test_missing_inventory_does_not_poll_unobserved_repository(self):
        self.github_discover.side_effect = EvidenceUnavailable("unavailable")
        result = self.collect()
        self.github_observe_branch.assert_not_called()
        self.assertIsNone(result["inventory_match"])
        self.assertEqual(result["collection_status"], "PARTIAL")

    def test_racing_branch_cannot_establish_alignment(self):
        self.source["reasons"] = ["branch_or_policy_changed_during_read"]
        self.assertEqual(self.collect()["repositories"][0]["alignment"], "UNAVAILABLE")

    def test_unmapped_target_remains_separate(self):
        self.inventory[REPO] = None
        self.vercel_discover_projects.return_value = {"projects": {}}
        row = self.collect()["repositories"][0]
        self.assertEqual(row["alignment"], "NO_MAPPED_VERCEL_TARGET")
        self.vercel_observe_production.assert_not_called()

    def test_invalid_inventory_is_rejected_before_network(self):
        self.inventory["other/repo"] = PROJECT
        with self.assertRaises(ValueError):
            self.collect()
        self.github_discover.assert_not_called()
        self.vercel_discover_projects.assert_not_called()
