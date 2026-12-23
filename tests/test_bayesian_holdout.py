"""Holdout scorer contract; fixtures are synthetic, not independent evidence."""

import unittest
import math
from datetime import datetime, timezone

from scripts.score_bayesian_holdout import score, strict_json


class HoldoutTests(unittest.TestCase):
    def setUp(self):
        self.cutoff = datetime(2026, 1, 2, tzinfo=timezone.utc)
        self.forecasts = [{"id": "a", "issued_at": "2026-01-01T00:00:00Z", "posterior": 0.75, "baseline": 0.5}]
        self.outcomes = [{"id": "a", "resolved_at": "2026-01-03T00:00:00Z", "outcome": True}]

    def test_scores_and_no_self_certification(self):
        report = score(self.forecasts, self.outcomes, self.cutoff)
        self.assertEqual(report["posterior"]["brier"], 0.0625)
        self.assertEqual(report["baseline"]["brier"], 0.25)
        self.assertEqual(sum(b["count"] for b in report["posterior"]["bins"]), 1)
        self.assertFalse(report["independent_acceptance"])

    def test_calibration_bins_share_exact_boundary_semantics(self):
        from app.metacognition import calibration_bins, expected_calibration_error

        below = math.nextafter(0.9, 0.0)
        forecasts = [
            {**self.forecasts[0], "id": "below", "posterior": below},
            {**self.forecasts[0], "id": "edge", "posterior": 0.9},
            {**self.forecasts[0], "id": "one", "posterior": 1.0},
        ]
        outcomes = [
            {**self.outcomes[0], "id": "below", "outcome": False},
            {**self.outcomes[0], "id": "edge", "outcome": True},
            {**self.outcomes[0], "id": "one", "outcome": True},
        ]
        report = score(forecasts, outcomes, self.cutoff)["posterior"]["bins"]
        rows = [(below, False), (0.9, True), (1.0, True)]
        self.assertEqual(report[8]["count"], 1)
        self.assertEqual(report[9]["count"], 2)
        self.assertEqual(
            [(b["count"], b["mean_prediction"], b["observed_rate"]) for b in report],
            calibration_bins(rows),
        )
        self.assertAlmostEqual(
            expected_calibration_error(rows), (below + 0.1) / 3
        )

    def test_invalid_join_and_temporal_order(self):
        for forecasts, outcomes in [
            (self.forecasts * 2, self.outcomes),
            (self.forecasts, self.outcomes * 2),
            (self.forecasts, []),
            (self.forecasts, [{**self.outcomes[0], "id": "b"}]),
            (self.forecasts, [{**self.outcomes[0], "resolved_at": "2026-01-02T00:00:00Z"}]),
            ([{**self.forecasts[0], "issued_at": "2026-01-03T00:00:00Z"}], self.outcomes),
            (self.forecasts, [{**self.outcomes[0], "outcome": 1}]),
        ]:
            with self.subTest(forecasts=forecasts, outcomes=outcomes), self.assertRaises(ValueError):
                score(forecasts, outcomes, self.cutoff)

    def test_invalid_probability_and_infinite_loss(self):
        for value in (True, "0.5", float("nan"), float("inf"), -1, 2):
            with self.subTest(value=value), self.assertRaises(ValueError):
                score([{**self.forecasts[0], "posterior": value}], self.outcomes, self.cutoff)
        report = score([{**self.forecasts[0], "posterior": 0}], self.outcomes, self.cutoff)
        self.assertIsNone(report["posterior"]["log_loss"])
        self.assertTrue(report["posterior"]["infinite_log_loss"])

    def test_tiny_negative_outcome_loss_preserves_precision(self):
        forecasts = [{**self.forecasts[0], "posterior": 1e-20}]
        outcomes = [{**self.outcomes[0], "outcome": False}]
        report = score(forecasts, outcomes, self.cutoff)
        self.assertGreater(report["posterior"]["log_loss"], 0)
        self.assertEqual(report["posterior"]["log_loss"], -math.log1p(-1e-20))

    def test_ambiguous_evidence_rejected(self):
        for raw in ('{"id":"a","id":"b"}', '[{"posterior":NaN}]', '[{"posterior":Infinity}]'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                strict_json(raw)
        with self.assertRaises(ValueError):
            score([{**self.forecasts[0], "id": " a"}], self.outcomes, self.cutoff)
