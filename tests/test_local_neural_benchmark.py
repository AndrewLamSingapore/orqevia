import json
import os
import unittest
from unittest.mock import patch

from scripts.qualify_local_neural_benchmark import cases, fixture, run_live, score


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


if __name__ == "__main__":
    unittest.main()
