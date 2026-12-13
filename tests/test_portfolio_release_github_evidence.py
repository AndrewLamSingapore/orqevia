"""Synthetic GitHub adapter tests; no real token or network."""

from datetime import datetime, timezone
import unittest
from unittest.mock import patch

from scripts.portfolio_release_github_evidence import EvidenceUnavailable, _get, discover, observe_branch


class TestGitHubEvidence(unittest.TestCase):
    now = datetime(2026, 12, 13, tzinfo=timezone.utc)
    def branch(self):
        return {
            "name": "main",
            "protected": True,
            "commit": {"sha": "a" * 40},
            "protection": {
                "required_status_checks": {
                    "contexts": ["quality"],
                    "checks": [{"context": "quality", "app_id": 1}],
                }
            },
        }

    def run_row(self):
        return {
            "name": "quality",
            "app": {"id": 1},
            "head_sha": "a" * 40,
            "status": "completed",
            "conclusion": "success",
            "completed_at": "2026-12-12T23:59:00Z",
        }

    def observe(self, rows, before=None, after=None):
        before = self.branch() if before is None else before
        after = before if after is None else after
        with patch(
            "scripts.portfolio_release_github_evidence._get",
            side_effect=[before, {"check_runs": rows}, after],
        ):
            return observe_branch("fixture", "owner/repo", "main", now=self.now)

    def test_ambiguous_provider_json_is_rejected(self):
        for raw in (b'{"status":"failure","status":"success"}',
                    b'{"app":{"id":2,"id":1}}', b'{"value":NaN}'):
            with self.subTest(raw=raw):
                with patch("scripts.portfolio_release_github_evidence.build_opener") as opener:
                    opener.return_value.open.return_value.__enter__.return_value.read.return_value = raw
                    with self.assertRaises(EvidenceUnavailable):
                        _get("fixture", "/user/repos")

    def test_boolean_or_float_app_id_is_not_provider_identity(self):
        for app_id in (True, 1.0):
            with self.subTest(app_id=app_id):
                self.assertFalse(self.observe([{**self.run_row(), "app": {"id": app_id}}])["required_checks_observed"])

    def test_duplicate_required_contexts_hold(self):
        before = self.branch()
        before["protection"]["required_status_checks"]["contexts"] = ["quality", "quality"]
        self.assertFalse(self.observe([self.run_row()], before=before)["required_checks_observed"])

    def test_clock_regression_at_end_of_collection_holds(self):
        from datetime import timedelta
        with patch("scripts.portfolio_release_github_evidence.datetime", wraps=datetime) as clock:
            clock.now.side_effect = [self.now, self.now - timedelta(seconds=120)]
            with patch("scripts.portfolio_release_github_evidence._get",
                       side_effect=[self.branch(), {"check_runs": [self.run_row()]}, self.branch()]):
                result = observe_branch("fixture", "owner/repo", "main")
        self.assertFalse(result["required_checks_observed"])
        self.assertIn("required_check_completion_unqualified", result["reasons"])

    def test_exact_provider_identity(self):
        result = self.observe([self.run_row()])
        self.assertTrue(result["required_checks_observed"])
        self.assertEqual(result["checks"][0]["completed_at"], "2026-12-12T23:59:00Z")
        self.assertEqual(result["observed_at"], self.now.isoformat())
        self.assertFalse(result["publication_authorized"])
        self.assertFalse(result["coverage_certified"])

    def test_completion_time_cannot_be_refreshed_by_collection(self):
        for value in (None, 123, "2026-12-12T23:00:00Z", "2026-12-13T00:00:01Z",
                      "2026-12-12T23:59:00", "invalid"):
            with self.subTest(value=value):
                result = self.observe([{**self.run_row(), "completed_at": value}])
                self.assertFalse(result["required_checks_observed"])
                self.assertIn("required_check_completion_unqualified", result["reasons"])
                self.assertEqual(result["checks"], [])

    def test_missing_completion_holds(self):
        row = self.run_row()
        del row["completed_at"]
        self.assertFalse(self.observe([row])["required_checks_observed"])

    def test_wrong_provider_and_duplicate_checks_hold(self):
        wrong = {**self.run_row(), "app": {"id": 2}}
        self.assertFalse(self.observe([wrong])["required_checks_observed"])
        self.assertFalse(self.observe([self.run_row(), self.run_row()])["required_checks_observed"])

    def test_wrong_sha_and_failed_check_hold(self):
        self.assertFalse(self.observe([{**self.run_row(), "head_sha": "b" * 40}])["required_checks_observed"])
        self.assertFalse(self.observe([{**self.run_row(), "conclusion": "failure"}])["required_checks_observed"])

    def test_branch_change_holds(self):
        after = {**self.branch(), "commit": {"sha": "b" * 40}}
        self.assertIn("branch_or_policy_changed_during_read", self.observe([self.run_row()], after=after)["reasons"])

    def test_unprotected_branch_holds(self):
        branch = {**self.branch(), "protected": False}
        with patch("scripts.portfolio_release_github_evidence._get", return_value=branch):
            self.assertFalse(observe_branch("fixture", "owner/repo", "main")["required_checks_observed"])

    def test_inventory_requires_owner_and_deduplicates(self):
        row = {"owner": {"login": "owner"}, "name": "repo", "default_branch": "main", "archived": False}
        with patch("scripts.portfolio_release_github_evidence._get", return_value=[row]):
            self.assertEqual(discover("fixture", "owner")["repositories"][0]["repository"], "owner/repo")
        with patch("scripts.portfolio_release_github_evidence._get", return_value=[row, row]):
            with self.assertRaises(EvidenceUnavailable):
                discover("fixture", "owner")

    def test_pagination_bound_fails_closed(self):
        row = {"owner": {"login": "owner"}, "name": "repo", "default_branch": "main", "archived": False}
        with patch("scripts.portfolio_release_github_evidence._get", return_value=[row] * 100):
            with self.assertRaises(EvidenceUnavailable):
                discover("fixture", "owner")


if __name__ == "__main__":
    unittest.main()
