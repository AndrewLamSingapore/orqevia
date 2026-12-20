"""Conditional probability correctness; synthetic calibration is not field evidence."""

import math
import random
import unittest
from decimal import Decimal, localcontext
from unittest.mock import patch

from app.hyper_inference.engines import run_engine
from app.metacognition import brier_score, expected_calibration_error, logarithmic_loss


def update(p, a, b, observed=True, **metadata):
    return run_engine(
        "reasoning.bayesian",
        dict(
            prior=p,
            likelihood_positive=a,
            likelihood_negative=b,
            evidence_observed=observed,
            **metadata,
        ),
    )


class ProbabilityIntegrityTests(unittest.TestCase):
    def test_generated_oracle_and_normalization(self):
        rng = random.Random(421369)
        with localcontext() as ctx:
            ctx.prec = 1800
            for _ in range(1000):
                p, a, b = (rng.random() for _ in range(3))
                observed = rng.choice((True, False))
                d, u, v = map(Decimal.from_float, (p, a, b))
                if not observed:
                    u, v = 1 - u, 1 - v
                x, y = d * u, (1 - d) * v
                result = update(p, a, b, observed)
                self.assertEqual(result.conclusion["posterior"], float(x / (x + y)))
                self.assertEqual(result.conclusion["posterior_complement"], float(y / (x + y)))
                self.assertAlmostEqual(sum(result.conclusion[k] for k in ("posterior", "posterior_complement")), 1)
                self.assertEqual(result.confidence, 0)
                self.assertFalse(result.grants_authority)
                # Equal likelihoods leave the prior unchanged.
                self.assertEqual(update(p, a, a, observed).conclusion["posterior"], p)

    def test_small_nonzero_and_boundary_rounding(self):
        result = update(1e-10, 0.9, 0.1)
        self.assertGreater(result.conclusion["posterior"], 0)
        result = update(5e-324, 5e-324, 1)
        self.assertEqual(result.conclusion["posterior"], 0)
        self.assertIn("binary64_boundary_rounding", result.uncertainties)
        self.assertEqual(result.conclusion["confidence_kind"], "not_assessed")

    def test_evidence_identity_integrity_and_reproducible_receipt(self):
        result = update(0.2, 0.8, 0.1, evidence_ids=["new"], prior_evidence_ids=["old"])
        self.assertEqual(result.evidence_ids, ("new",))
        self.assertEqual(result.conclusion["prior_evidence_ids"], ("old",))
        self.assertEqual(result.conclusion["prior"], 0.2)
        for metadata in (
            {"evidence_ids": ["dup", "dup"]},
            {"evidence_ids": ["dup"], "prior_evidence_ids": ["dup"]},
            {"evidence_ids": "bad"},
            {"evidence_ids": [" "]},
        ):
            with self.assertRaises(ValueError):
                update(0.2, 0.8, 0.1, **metadata)
        self.assertIn("parameter_grounding_and_calibration_unverified", result.uncertainties)

    def test_synthetic_calibration_and_proper_scoring(self):
        # Independent contingency counts: 100 H, 900 not-H; of those 80 and 90
        # observe E. The other 20 and 810 observe not-E.
        yes = update(0.1, 0.8, 0.1).conclusion["posterior"]
        no = update(0.1, 0.8, 0.1, False).conclusion["posterior"]
        rows = [(yes, True)] * 80 + [(yes, False)] * 90 + [(no, True)] * 20 + [(no, False)] * 810
        baseline = [(0.1, outcome) for _, outcome in rows]
        self.assertAlmostEqual(expected_calibration_error(rows), 0, places=14)
        self.assertLess(brier_score(rows), brier_score(baseline))
        self.assertLess(logarithmic_loss(rows), logarithmic_loss(baseline))
        self.assertEqual(logarithmic_loss([(0, True)]), math.inf)
        self.assertEqual(logarithmic_loss([(1, False)]), math.inf)
        self.assertGreater(logarithmic_loss([(1e-15, False)]), 0)
        self.assertGreater(brier_score([(1e-5, False)]), 0)
        for metric in (brier_score, expected_calibration_error, logarithmic_loss):
            with self.assertRaises(ValueError):
                metric([(10**500, True)])

    def test_distribution_requires_explicit_normalized_mass(self):
        sample = run_engine("reasoning.probabilistic", {"values": [0.5, 0.5]})
        self.assertIsNone(sample.conclusion["entropy"])
        self.assertEqual(sample.confidence, 0)
        mass = run_engine("reasoning.probabilistic", {"values": [0.5, 0.5], "method": "distribution"})
        self.assertAlmostEqual(mass.conclusion["entropy"], math.log(2))
        for values in ([0.5, 0.6], [True, False], ["1"], [-1, 2]):
            with self.assertRaises(ValueError):
                run_engine("reasoning.probabilistic", {"values": values, "method": "distribution"})

    def test_existing_observation_path_only_exports_status(self):
        with patch("app.hyper_inference.engines.span") as span:
            update(0.2, 0.8, 0.1, evidence_ids=["private"])
            update(0.2, 0, 0)
        self.assertEqual(span.call_count, 2)
        observation = span.return_value.__enter__.return_value
        self.assertEqual(
            [call.args for call in observation.set_attribute.call_args_list],
            [("status", "computed"), ("status", "abstained")],
        )
        self.assertNotIn("private", repr(span.mock_calls))

    def test_exported_span_preserves_privacy(self):
        from app import observability
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.sampling import ALWAYS_ON
        from opentelemetry.sdk.trace.export import SimpleSpanProcessor
        from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

        exporter = InMemorySpanExporter()
        provider = TracerProvider(sampler=ALWAYS_ON)
        provider.add_span_processor(SimpleSpanProcessor(exporter))
        self.addCleanup(provider.shutdown)
        with patch.object(observability, "_TRACER", provider.get_tracer("fixture")):
            update(0.231, 0.821, 0.112, evidence_ids=["private-evidence-sentinel"])
            update(0.2, 0, 0)
        spans = exporter.get_finished_spans()
        self.assertEqual(len(spans), 2)
        for receipt, status in zip(spans, ("computed", "abstained")):
            self.assertEqual(
                dict(receipt.attributes), {"component": "inference", "operation": "bayesian", "status": status}
            )
            self.assertNotIn("private-evidence-sentinel", receipt.to_json())
            self.assertFalse(receipt.events)
