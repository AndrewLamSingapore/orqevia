"""PRI-004 synthetic local journal tests; no publication or provider access."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest

from scripts.portfolio_release_reservation import (
    close_review,
    initialize,
    reserve,
    resolution_digest,
    snapshot,
)


class TestPortfolioReleaseReservation(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "review.sqlite"
        initialize(self.path)
        self.now = datetime(2026, 12, 10, tzinfo=timezone.utc)
        self.inventory = {"owner/a": "a", "owner/b": "b"}

    def candidate(self, name, now=None, artifact="b"):
        stamp = (now or self.now).isoformat()
        row = {
            "repository": "owner/" + name,
            "target": name,
            "source_sha": "a" * 40,
            "artifact_sha256": artifact * 64,
            "deployed_artifact_sha256": "c" * 64,
            "observed_at": stamp,
            "required_checks": ["CI"],
            "checks": {
                "CI": {
                    "source_sha": "a" * 40,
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
            row[key] = {
                "source_sha": "a" * 40,
                "result": "pass",
                "evidence_sha256": "d" * 64,
                "observed_at": stamp,
            }
        for gate in ("canary", "recovery"):
            row[gate].update(artifact_sha256=row["artifact_sha256"], environment="isolated")
        row["recovery"].update(recovery_artifact_sha256=row["deployed_artifact_sha256"], data_compatible=True)
        return row

    def admit(self, rows, now=None):
        return reserve(self.path, self.inventory, self.inventory, rows, now=now or self.now,
                       required_checks_by_repository={name: ["CI"] for name in self.inventory})

    def close(self, identifier):
        return close_review(
            self.path,
            identifier,
            resolution_sha256=resolution_digest(b"synthetic review closed"),
            now=self.now,
        )

    def test_concurrent_reservations_are_serialized(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda name: self.admit([self.candidate(name)]), ["a", "b"]))
        self.assertCountEqual(
            [x["decision"] for x in results],
            ["REVIEW_RESERVED", "HOLD_ACTIVE_REVIEW"],
        )
        self.assertEqual(len(snapshot(self.path)), 1)
        self.assertTrue(all(not x["publication_authorized"] for x in results))

    def test_restart_and_no_automatic_expiry(self):
        result = self.admit([self.candidate("a")])
        initialize(self.path)
        later = self.now + timedelta(days=1)
        blocked = self.admit([self.candidate("b", later)], later)
        self.assertEqual(blocked["decision"], "HOLD_ACTIVE_REVIEW")
        self.assertEqual(snapshot(self.path)[0]["reservation_id"], result["reservation_id"])

    def test_close_and_deduplicate_across_restart(self):
        result = self.admit([self.candidate("a")])
        self.assertEqual(self.close(result["reservation_id"])["decision"], "REVIEW_CLOSED")
        initialize(self.path)
        self.assertEqual(
            self.admit([self.candidate("a")])["decision"],
            "HOLD_PREVIOUSLY_REVIEWED_ARTIFACT",
        )
        next_result = self.admit([self.candidate("a"), self.candidate("b")])
        self.assertEqual(next_result["decision"], "REVIEW_RESERVED")
        active = [row for row in snapshot(self.path) if row["status"] == "ACTIVE"]
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["repository"], "owner/b")
        self.assertEqual(active[0]["reservation_id"], next_result["reservation_id"])

    def test_close_requires_exact_active_id(self):
        result = self.admit([self.candidate("a")])
        self.assertEqual(self.close("0" * 32)["decision"], "HOLD_UNKNOWN_OR_CLOSED_REVIEW")
        self.assertEqual(snapshot(self.path)[0]["status"], "ACTIVE")
        self.close(result["reservation_id"])
        self.assertEqual(
            self.close(result["reservation_id"])["decision"],
            "HOLD_UNKNOWN_OR_CLOSED_REVIEW",
        )

    def test_invalid_evidence_and_conflict_do_not_reserve(self):
        invalid = self.candidate("a")
        del invalid["security"]
        result = self.admit([invalid, self.candidate("a")])
        self.assertEqual(result["decision"], "HOLD_OR_NO_CHANGE")
        self.assertEqual(snapshot(self.path), [])

    def test_quota_and_identical_artifact_do_not_reserve(self):
        row = self.candidate("a")
        row["quota"]["restricted"] = True
        self.assertEqual(self.admit([row])["decision"], "HOLD_OR_NO_CHANGE")
        row["quota"]["restricted"] = False
        row["deployed_artifact_sha256"] = row["artifact_sha256"]
        row["recovery"]["recovery_artifact_sha256"] = row["artifact_sha256"]
        self.assertEqual(self.admit([row])["decision"], "HOLD_OR_NO_CHANGE")
        self.assertEqual(snapshot(self.path), [])

    def test_missing_database_fails_without_recreation(self):
        self.path.unlink()
        with self.assertRaises(sqlite3.OperationalError):
            self.admit([self.candidate("a")])
        self.assertFalse(self.path.exists())


if __name__ == "__main__":
    unittest.main()
