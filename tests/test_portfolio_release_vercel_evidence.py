"""Synthetic Vercel observations; never use real credentials."""

import unittest
from unittest.mock import patch

from scripts.portfolio_release_github_evidence import EvidenceUnavailable
from scripts.portfolio_release_vercel_evidence import _get, discover_projects, observe_production

_TEAM = "team_fixture"
_PROJECT = "prj_fixture"
_DEPLOYMENT = "dpl_fixture"
_GET = "scripts.portfolio_release_vercel_evidence._get"


class TestVercelEvidence(unittest.TestCase):
    def project(self):
        return {
            "id": _PROJECT,
            "accountId": _TEAM,
            "link": {"type": "github", "org": "owner", "repo": "repo"},
            "targets": {"production": {"id": _DEPLOYMENT}},
        }

    def deployment(self):
        return {
            "id": _DEPLOYMENT,
            "projectId": _PROJECT,
            "target": "production",
            "readyState": "READY",
            "meta": {"githubOrg": "owner", "githubRepo": "repo", "githubCommitSha": "a" * 40},
        }

    def observe(self, project=None, deployment=None, after=None):
        project = self.project() if project is None else project
        deployment = self.deployment() if deployment is None else deployment
        after = project if after is None else after
        with patch(_GET, side_effect=[project, deployment, after]):
            return observe_production("fixture", _TEAM, _PROJECT, "owner/repo")

    def test_ambiguous_provider_json_is_rejected(self):
        for raw in (b'{"target":"preview","target":"production"}',
                    b'{"meta":{"githubCommitSha":"a","githubCommitSha":"b"}}', b'{"value":Infinity}'):
            with self.subTest(raw=raw):
                with patch("scripts.portfolio_release_vercel_evidence.build_opener") as opener:
                    opener.return_value.open.return_value.__enter__.return_value.read.return_value = raw
                    with self.assertRaises(EvidenceUnavailable):
                        _get("fixture", _TEAM, "/v9/projects")

    def test_production_observation_is_not_permission(self):
        result = self.observe()
        self.assertEqual(result["source_sha"], "a" * 40)
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["quota_verified"])
        self.assertFalse(result["public_alias_verified"])
        self.assertIsNone(result["artifact_sha256"])

    def test_missing_pointer_and_wrong_mapping_hold(self):
        for project in ({**self.project(), "targets": {}}, {**self.project(), "link": {}}):
            with self.assertRaises(EvidenceUnavailable):
                self.observe(project=project)

    def test_preview_and_other_project_hold(self):
        for deployment in (
            {**self.deployment(), "target": None},
            {**self.deployment(), "projectId": "prj_other"},
        ):
            with self.assertRaises(EvidenceUnavailable):
                self.observe(deployment=deployment)

    def test_pointer_change_holds(self):
        with self.assertRaises(EvidenceUnavailable):
            self.observe(after={**self.project(), "targets": {"production": {"id": "dpl_other"}}})

    def test_discovery_pagination(self):
        first = {"projects": [{"id": _PROJECT, "name": "one"}], "pagination": {"count": 1, "next": 100}}
        second = {"projects": [{"id": "prj_second", "name": "two"}], "pagination": {"count": 1, "next": None}}
        with patch(_GET, side_effect=[first, second]):
            result = discover_projects("fixture", _TEAM)
        self.assertEqual(len(result["projects"]), 2)
        self.assertFalse(result["coverage_certified"])

    def test_duplicate_project_or_bad_count_holds(self):
        row = {"id": _PROJECT, "name": "one"}
        for response in (
            {"projects": [row, row], "pagination": {"count": 2}},
            {"projects": [row], "pagination": {"count": 0}},
        ):
            with patch(_GET, return_value=response):
                with self.assertRaises(EvidenceUnavailable):
                    discover_projects("fixture", _TEAM)


if __name__ == "__main__":
    unittest.main()
