"""Synthetic estate projection tests; no host or provider access."""

from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from app.estate_observation_projection import project, read_configured

NOW = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
SHA = "a" * 40


def fixture():
    return {
        "schema": "orqevia.estate-cloud-observation.v1",
        "collection_status": "OBSERVED",
        "completed_at": NOW.isoformat(),
        "runtime_verified": False,
        "publication_authorized": False,
        "execution_authorized": False,
        "coverage_certified": False,
        "repositories": [
            {
                "repository": "owner/repo",
                "project": "prj_test",
                "source_sha": SHA,
                "deployed_source_sha": SHA,
                "source_observed_at": NOW.isoformat(),
                "deployment_observed_at": NOW.isoformat(),
                "alignment": "MATCHED",
                "private": "do not expose",
            }
        ],
        "private": "do not expose",
    }


class EstateProjectionTests(unittest.TestCase):
    def test_allowlisted_report_never_grants_authority(self):
        out = project(fixture(), NOW)
        self.assertEqual(out["state"], "REPORTED")
        self.assertEqual(out["repositories"][0]["alignment"], "MATCHED")
        self.assertNotIn("do not expose", str(out))
        self.assertFalse(out["runtime_verified"])
        self.assertFalse(out["execution_authorized"])

    def test_stale_parent_cannot_render_rows(self):
        data = fixture()
        data["completed_at"] = (NOW - timedelta(seconds=901)).isoformat()
        self.assertEqual(project(data, NOW)["state"], "STALE")
        self.assertEqual(project(data, NOW)["repositories"], [])

    def test_fresh_parent_does_not_renew_child(self):
        data = fixture()
        data["repositories"][0]["source_observed_at"] = (NOW - timedelta(seconds=901)).isoformat()
        row = project(data, NOW)["repositories"][0]
        self.assertIsNone(row["source_sha"])
        self.assertEqual(row["alignment"], "PARTIAL_OR_STALE")

    def test_claimed_alignment_is_recomputed(self):
        data = fixture()
        data["repositories"][0]["deployed_source_sha"] = "b" * 40
        self.assertEqual(project(data, NOW)["repositories"][0]["alignment"], "DIFFERENT_REVISIONS")

    def test_authority_and_malformed_identity_rejected(self):
        data = fixture()
        data["execution_authorized"] = True
        self.assertEqual(project(data, NOW)["state"], "UNAVAILABLE")
        data = fixture()
        data["repositories"][0]["repository"] = "<script>"
        self.assertEqual(project(data, NOW)["state"], "UNAVAILABLE")

    def test_duplicate_rows_rejected(self):
        data = fixture()
        data["repositories"].append(dict(data["repositories"][0]))
        self.assertEqual(project(data, NOW)["state"], "UNAVAILABLE")

    def test_missing_configuration_is_explicit(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(read_configured()["state"], "NOT_CONFIGURED")
