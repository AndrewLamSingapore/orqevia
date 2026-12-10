"""Synthetic read-only preflight contracts."""

import unittest
from unittest.mock import patch

from scripts.portfolio_release_github_evidence import EvidenceUnavailable
from scripts.portfolio_release_preflight import preflight

_MODULE = "scripts.portfolio_release_preflight"
_REPO = "owner/repo"
_PROJECT = "prj_fixture"


class TestPreflight(unittest.TestCase):
    def observe(self, *, inventory=None, names=None, projects=None, checks=True, deployed=None, failure=False):
        if inventory is None:
            inventory = {_REPO: _PROJECT}
        if names is None:
            names = [_REPO]
        if projects is None:
            projects = {_PROJECT: "repo"}
        with (
            patch(_MODULE + ".github.discover", return_value={"repositories": [{"repository": n} for n in names]}),
            patch(_MODULE + ".vercel.discover_projects", return_value={"projects": projects}),
            patch(
                _MODULE + ".github.observe_branch",
                return_value={
                    "source_sha": "a" * 40,
                    "required_checks_observed": checks,
                    "reasons": [] if checks else ["required_check_missing_or_ambiguous"],
                },
            ),
            patch(
                _MODULE + ".vercel.observe_production",
                return_value={"source_sha": deployed or "b" * 40, "deployment": "dpl_fixture"},
                side_effect=EvidenceUnavailable("missing") if failure else None,
            ),
        ):
            return preflight(
                "fixture", "fixture", owner="owner", team="team_fixture", inventory=inventory, repository=_REPO
            )

    def test_successful_reads_are_still_hold(self):
        result = self.observe()
        self.assertEqual(result["decision"], "HOLD")
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["quota_reserved"])
        self.assertIn("quota_and_cost_unverified", result["reasons"])
        self.assertEqual(result["source_sha"], "a" * 40)

    def test_inventory_mismatch(self):
        result = self.observe(names=[_REPO, "owner/extra"], projects={})
        self.assertIn("github_inventory_mismatch", result["reasons"])
        self.assertIn("vercel_inventory_mismatch", result["reasons"])

    def test_required_check_missing(self):
        self.assertIn("required_github_checks_unverified", self.observe(checks=False)["reasons"])

    def test_unavailable_provider(self):
        result = self.observe(failure=True)
        self.assertIn("vercel_production_evidence_unavailable", result["reasons"])
        self.assertIsNone(result["deployed_source_sha"])

    def test_same_source_is_not_artifact_proof(self):
        self.assertIn("same_source_not_proof_of_identical_artifact", self.observe(deployed="a" * 40)["reasons"])

    def test_duplicate_targets(self):
        result = self.observe(inventory={_REPO: _PROJECT, "owner/extra": _PROJECT})
        self.assertIn("expected_project_identity_duplicate", result["reasons"])


if __name__ == "__main__":
    unittest.main()
