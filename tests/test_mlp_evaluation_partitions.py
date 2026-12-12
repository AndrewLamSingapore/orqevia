"""Regression coverage for the offline evaluation metadata preflight."""

import copy
import hashlib
import unittest

from scripts.check_mlp_evaluation_partitions import audit_partitions


def fixture():
    return {
        name: [
            {
                "row_id": f"{name}-{index}",
                "group_id": f"{name}-device",
                "observation_sha256": hashlib.sha256(f"{name}-{index}".encode()).hexdigest(),
                "observed_at": f"2026-01-{day:02d}T0{index}:00:00+00:00",
            }
            for index in range(2)
        ]
        for name, day in (("train", 1), ("validation", 2), ("test", 3))
    }


class EvaluationPartitionTests(unittest.TestCase):
    def test_valid_manifest_order_and_timezone_normalization(self):
        rows = fixture()
        result = audit_partitions(rows, chronological=True)
        self.assertEqual(result["counts"], {"train": 2, "validation": 2, "test": 2})
        self.assertTrue(result["metadata_checks_passed"])
        self.assertFalse(result["production_qualified"])
        self.assertFalse(result["action_authorized"])
        reordered = {name: list(reversed(items)) for name, items in reversed(list(rows.items()))}
        reordered["train"][1]["observed_at"] = "2026-01-01T08:00:00+08:00"
        self.assertEqual(result["manifest_sha256"], audit_partitions(reordered, chronological=True)["manifest_sha256"])

    def test_disjoint_id_group_and_observation_checks(self):
        for field in ("row_id", "group_id", "observation_sha256"):
            rows = fixture()
            rows["test"][0][field] = rows["train"][0][field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit_partitions(rows, chronological=True)

    def test_chronological_overlap_naive_and_timezone_reversal(self):
        for timestamp in ("2026-01-01T01:00:00+00:00", "2026-01-02T00:00:00", "2026-01-01T08:30:00+08:00"):
            rows = fixture()
            rows["validation"][0]["observed_at"] = timestamp
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                audit_partitions(rows, chronological=True)

        # January 2 03:00 +08:00 is January 1 19:00 UTC, after the training maximum.
        rows = fixture()
        rows["validation"][0]["observed_at"] = "2026-01-02T03:00:00+08:00"
        self.assertTrue(audit_partitions(rows, chronological=True)["metadata_checks_passed"])

    def test_invalid_shape_and_missing_constraints(self):
        rows = fixture()
        with self.assertRaises(ValueError):
            audit_partitions(rows, grouped=False)
        for mutation in ("empty", "unknown", "fingerprint", "oversize"):
            changed = copy.deepcopy(rows)
            if mutation == "empty":
                changed["test"] = []
            elif mutation == "unknown":
                changed["test"][0]["extra"] = "unknown"
            elif mutation == "fingerprint":
                changed["test"][0]["observation_sha256"] = "not-a-digest"
            else:
                changed["test"] *= 5001
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                audit_partitions(changed, chronological=True)

    def test_modes_can_be_used_independently(self):
        rows = fixture()
        grouped = {
            name: [{k: v for k, v in row.items() if k != "observed_at"} for row in items]
            for name, items in rows.items()
        }
        chronological = {
            name: [{k: v for k, v in row.items() if k != "group_id"} for row in items] for name, items in rows.items()
        }
        self.assertTrue(audit_partitions(grouped)["metadata_checks_passed"])
        self.assertTrue(audit_partitions(chronological, grouped=False, chronological=True)["metadata_checks_passed"])


if __name__ == "__main__":
    unittest.main()
