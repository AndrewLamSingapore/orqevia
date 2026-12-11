import json
import os
import unittest
from unittest.mock import patch

from scripts.qualify_local_neural_benchmark import case_family, cases, fixture, run_live, score


class LocalNeuralBenchmarkTests(unittest.TestCase):
    def test_fixture_is_not_live_model(self):
        with patch("socket.socket", side_effect=AssertionError("network forbidden")):
            result = score(fixture, 17, 4)
        self.assertEqual(result["fixture_metrics"]["accepted"], 4)
        self.assertEqual(result["fixture_metrics"]["coverage"], 1)
        self.assertFalse(result["fixture_metrics"]["model_invoked"])
        self.assertFalse(result["fixture_metrics"]["calibration_established"])

    def test_incorrect_response_and_missing_model(self):
        def incorrect(request):
            proposal = json.loads(fixture(request))
            proposal["result"]["batches"] += 1
            return json.dumps(proposal)

        result = score(incorrect, 17, 2)
        self.assertEqual(result["fixture_metrics"]["accepted"], 0)
        self.assertTrue(all(row["verdict"]["status"] == "CONSTRAINT_REJECTED" for row in result["rows"]))

        def unavailable(_request):
            raise TimeoutError("fixture timeout")

        result = score(unavailable, 17, 2)
        self.assertEqual(result["fixture_metrics"]["scored"], 0)
        self.assertTrue(all(row["verdict"]["status"] == "INVALID_RESPONSE" for row in result["rows"]))

    def test_live_refused_without_explicit_profile(self):
        with patch.dict(os.environ, {}, clear=True):
            with patch("socket.socket", side_effect=AssertionError("network forbidden")):
                with self.assertRaises(PermissionError):
                    run_live(17, 1)

    def test_seed_reproducibility_and_budget(self):
        self.assertEqual(cases(17, 4), cases(17, 4))
        for seed, count in ((-1, 1), (17, 0), (17, 13), (True, 1)):
            with self.subTest(seed=seed, count=count), self.assertRaises(ValueError):
                cases(seed, count)


    def test_structured_cases_cover_reasoning_boundaries(self):
        dataset = cases(17, 6)
        families = [case_family(q, u) for q, u in dataset]
        self.assertEqual(families[:3], ["exact_multiple", "one_over_multiple", "one_under_multiple"])
        self.assertIn("unit_capacity", families)
        self.assertEqual(families.count("under_capacity"), 2)
        self.assertTrue(all(1 <= q <= 100000 and 1 <= u <= 100000 for q, u in dataset))

    def test_dataset_identity_and_family_counts(self):
        first = score(fixture, 17, 6)
        second = score(fixture, 17, 6)
        self.assertEqual(first["dataset_sha256"], second["dataset_sha256"])
        self.assertNotEqual(first["dataset_sha256"], score(fixture, 18, 6)["dataset_sha256"])
        self.assertEqual(sum(row["total"] for row in first["by_family"].values()), 6)
        self.assertEqual(sum(row["correct"] for row in first["by_family"].values()), 6)
        self.assertFalse(first["independent_external_dataset"])
        self.assertFalse(first["production_qualified"])
        for row in first["rows"]:
            self.assertEqual(len(row["response_sha256"]), 64)
            self.assertGreaterEqual(row["generation_ms"], 0)

    def test_failures_remain_in_family_denominators(self):
        result = score(lambda request: "invalid", 17, 6)
        self.assertEqual(sum(row["total"] for row in result["by_family"].values()), 6)
        self.assertEqual(sum(row["correct"] for row in result["by_family"].values()), 0)
        self.assertEqual(result["fixture_metrics"]["accepted"], 0)


if __name__ == "__main__":
    unittest.main()
