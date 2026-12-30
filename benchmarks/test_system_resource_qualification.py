import unittest

from system_resource_qualification import summarize, validate_snapshot


def fixture_trials():
    return [
        {
            "pair": pair,
            "mode": mode,
            "workload": {"simulation": {"summary_sha256": ["a"] * 12}},
            "metrics": {"scenario_response_bytes": 10 if mode == "retain" else 1, "lifetime_peak_bytes": pair * 100},
        }
        for pair in (1, 2, 3)
        for mode in ("retain", "compact")
    ]


class QualificationTest(unittest.TestCase):
    def test_reports_all_modes_even_without_memory_improvement(self):
        result = summarize(fixture_trials())
        self.assertEqual(result["lifetime_peak_bytes"]["compact"], {"median": 200, "min": 100, "max": 300})

    def test_seed_mismatch_fails(self):
        rows = fixture_trials()
        rows[0]["workload"]["simulation"]["summary_sha256"][0] = "b"
        with self.assertRaisesRegex(RuntimeError, "Seeded results differ"):
            summarize(rows)

    def test_incomplete_trials_fail(self):
        with self.assertRaisesRegex(RuntimeError, "Incomplete trials"):
            summarize(fixture_trials()[:-1])

    def test_response_regression_fails(self):
        rows = fixture_trials()
        rows[1]["metrics"]["scenario_response_bytes"] = 11
        with self.assertRaisesRegex(RuntimeError, "Compact mode did not reduce"):
            summarize(rows)

    def test_oom_fails(self):
        sample = {
            "swap_bytes": 0,
            "memory_events": {"oom": 1, "oom_kill": 0, "max": 0},
            "peak_bytes": 10,
            "current_bytes": 9,
        }
        with self.assertRaisesRegex(RuntimeError, "memory limit event"):
            validate_snapshot({"aggregate": sample})
