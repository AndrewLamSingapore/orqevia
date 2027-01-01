"""Small numerical proof of the governed local MLP candidate path."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import mlp_fabric
from app.mlp_fabric import (
    MLPConfig, MLPCapabilityFabric, approve_candidate, load_artifact,
    save_artifact, train_candidate, validate_artifact,
    _forward, _sigmoid, _transform,
)


class MLPCapabilityTests(unittest.TestCase):
    @staticmethod
    def verify_approval(approval):
        return (approval.get("receipt") == {"id": "independent-fixture-review"} and
                approval.get("reviewer") == "fixture-reviewer" and
                approval.get("requesting_agent_id") == "a12")

    @staticmethod
    def verify_decision(decision):
        return decision.get("decision_id") == "independent-fixture-authority"

    def approve(self, candidate):
        return approve_candidate(candidate, reviewer="fixture-reviewer", requesting_agent_id="a12",
                                 rationale="Synthetic held-out fixture exceeds simple baseline",
                                 receipt={"id": "independent-fixture-review"},
                                 verify_approval=self.verify_approval)

    def fabric(self):
        return MLPCapabilityFabric(verify_approval=self.verify_approval,
                                   verify_capability_decision=self.verify_decision)

    @classmethod
    def setUpClass(cls):
        cls.regression_rows = [{"x": float(i) / 10} for i in range(-30, 30)]
        cls.regression_labels = [row["x"] ** 2 for row in cls.regression_rows]
        cls.classification_rows = [
            {"x": float(i) / 10, "y": float(j) / 10}
            for i in range(-5, 6) if i for j in range(-5, 6) if j
        ]
        cls.classification_labels = [float(row["x"] * row["y"] > 0)
                                     for row in cls.classification_rows]

    def test_regression_training_evaluation_and_agent_inference(self):
        config = MLPConfig("regression", ("x",), hidden_layers=(8,), activation="relu",
                           seed=12, epochs=250)
        candidate = train_candidate(config, self.regression_rows, self.regression_labels,
                                    dataset_reference="fixture:quadratic-v1")
        self.assertEqual(candidate["approval_state"], "CANDIDATE")
        self.assertLess(candidate["evaluation_result"]["test"]["mae"], 0.25)
        self.assertLess(candidate["evaluation_result"]["test"]["mae"],
                        candidate["evaluation_result"]["baseline_test"]["mae"])
        second = train_candidate(config, self.regression_rows, self.regression_labels,
                                 dataset_reference="fixture:quadratic-v1")
        self.assertEqual(candidate["model_artifact_hash"], second["model_artifact_hash"])
        fabric = self.fabric()
        with self.assertRaises(ValueError):
            fabric.register(candidate)
        with self.assertRaises(PermissionError):
            approve_candidate(candidate, reviewer="fixture-reviewer", requesting_agent_id="a12",
                              rationale="Fixture review", receipt={"id": "independent-fixture-review"})
        approved = self.approve(candidate)
        with tempfile.TemporaryDirectory() as temp:
            artifact_path = Path(temp) / "model.json"
            save_artifact(artifact_path, approved)
            loaded = load_artifact(artifact_path)
            model_id = fabric.register(loaded)
        self.assertTrue(fabric.discover("ml.mlp.regression"))
        self.assertFalse(fabric.discover("ml.mlp.classification"))
        self.assertNotEqual(fabric.discover("ml.mlp.train"), fabric.discover("ml.mlp.inference"))
        certification = {"agent_id": "a12", "capability_id": "responsibility.a12",
                         "level": "L7", "trust_state": "L7-CURRENT", "health": "HEALTHY"}
        decision = {"decision_id": "independent-fixture-authority", "agent_id": "a12",
                    "capability": "ml.mlp.regression", "model_id": model_id,
                    "model_artifact_hash": approved["model_artifact_hash"], "trace_id": "fixture-1"}
        output = fabric.infer_for_agent("a12", model_id, [{"x": 0.5}], trace_id="fixture-1",
                                        certification=certification, capability_decision=decision,
                                        runtime_healthy=True)
        self.assertAlmostEqual(output["output"][0], 0.25, delta=0.2)
        self.assertEqual(output["agent_route_state"], "READY")
        self.assertEqual(output["mlp_capability"], "ml.mlp.regression")
        self.assertEqual(output["artifact_hash"], candidate["model_artifact_hash"])
        self.assertEqual(fabric.health(model_id)["inferences"], 1)
        revalidation = fabric.evaluate(model_id, [{"x": 0.5}], [0.25])
        self.assertEqual(revalidation["quality_decision"], "REVIEW_REQUIRED")
        self.assertLess(revalidation["metrics"]["mae"], 0.2)
        for tamper in ({"capability": "ml.mlp.classification"}, {"model_id": "other"},
                       {"trace_id": "other"}, {"decision_id": "self-asserted"}):
            with self.assertRaises(PermissionError):
                fabric.infer_for_agent("a12", model_id, [{"x": 0.5}], trace_id="fixture-1",
                                       certification=certification,
                                       capability_decision={**decision, **tamper}, runtime_healthy=True)
        with self.assertRaises(PermissionError):
            fabric.infer_for_agent("a12", model_id, [{"x": 0.5}], trace_id="fixture-1",
                                   certification=certification, capability_decision=decision,
                                   runtime_healthy=False)
        without_decision_verifier = MLPCapabilityFabric(verify_approval=self.verify_approval)
        without_decision_verifier.register(approved)
        with self.assertRaises(PermissionError):
            without_decision_verifier.infer_for_agent(
                "a12", model_id, [{"x": 0.5}], trace_id="fixture-1",
                certification=certification, capability_decision=decision, runtime_healthy=True)

    def test_classification_and_input_contract(self):
        candidate = train_candidate(MLPConfig("classification", ("x", "y"), hidden_layers=(8,),
                                              seed=8, epochs=250), self.classification_rows,
                                    self.classification_labels, dataset_reference="fixture:xor-v1")
        self.assertGreaterEqual(candidate["evaluation_result"]["test"]["accuracy"], 0.8)
        self.assertGreater(candidate["evaluation_result"]["test"]["accuracy"],
                           candidate["evaluation_result"]["baseline_test"]["accuracy"])
        approved = self.approve(candidate)
        fabric = self.fabric()
        model_id = fabric.register(approved)
        with self.assertRaises(ValueError):
            fabric.register(approved)
        output = fabric.infer(model_id, [{"x": 0.4, "y": 0.4}, {"x": -0.4, "y": 0.4}], trace_id="class-1")
        self.assertGreater(output["output"][0], 0.5)
        self.assertLess(output["output"][1], 0.5)
        for invalid in ([{"x": 1}], [{"x": 1, "y": None}], [{"x": float("nan"), "y": 2}],
                        [{"x": 1, "y": 2, "z": 3}], [{"x": 10**309, "y": 2}],
                        [{"x": -(10**309), "y": 2}]):
            with self.assertRaises(ValueError):
                fabric.infer(model_id, invalid, trace_id="invalid")
        self.assertEqual(fabric.health(model_id)["input_validation_failures"], 6)
        self.assertEqual(fabric.health(model_id)["last_failure"]["kind"], "ValueError")

    def test_nonfinite_intermediates_rejected_before_saturating_activations(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.assertRaises(ArithmeticError):
                _sigmoid(value)
        self.assertEqual(_sigmoid(0.0), 0.5)
        with self.assertRaises(ArithmeticError):
            _transform([1e308], {"mean": [-1e308], "scale": [1.0]})
        self.assertEqual(_transform([3.0], {"mean": [1.0], "scale": [2.0]}), [1.0])
        for activation in ("tanh", "relu"):
            for weights, inputs in (([1e308], [1e308]), ([1e308, -1e308], [1e308, 1e308])):
                layers = [{"weights": [weights], "biases": [0.0]},
                          {"weights": [[1.0]], "biases": [0.0]}]
                for task in ("classification", "regression"):
                    with self.assertRaises(ArithmeticError):
                        _forward(inputs, layers, task, activation)
        with self.assertRaises(ArithmeticError):
            _forward([1e308], [{"weights": [[1e308]], "biases": [0.0]}], "classification", "tanh")

    def test_registered_inference_rejects_normalization_overflow_without_success_receipt(self):
        candidate = train_candidate(MLPConfig("classification", ("x", "y"), hidden_layers=(8,),
                                              seed=8, epochs=250), self.classification_rows,
                                    self.classification_labels, dataset_reference="fixture:finite-overflow")
        fabric = self.fabric()
        model_id = fabric.register(self.approve(candidate))
        with self.assertRaises(ArithmeticError):
            fabric.infer(model_id, [{"x": sys.float_info.max, "y": 0.4}], trace_id="overflow")
        health = fabric.health(model_id)
        self.assertEqual(health["inferences"], 0)
        self.assertEqual(health["failures"], 1)
        self.assertIsNone(health["last_verified"])
        self.assertEqual(health["last_failure"]["kind"], "ArithmeticError")
        self.assertGreater(fabric.infer(model_id, [{"x": 0.4, "y": 0.4}], trace_id="valid")["output"][0], 0.5)

    def test_artifact_identity_and_untrusted_format_rejection(self):
        candidate = train_candidate(MLPConfig("regression", ("x",), epochs=5),
                                    self.regression_rows, self.regression_labels,
                                    dataset_reference="fixture:linear-v1")
        for mutation in (lambda a: a["weights"][0]["weights"][0].append(10),
                         lambda a: a.update(model_id="anonymous"),
                         lambda a: a.update(framework="pickle")):
            bad = copy.deepcopy(candidate)
            mutation(bad)
            with self.assertRaises(ValueError):
                validate_artifact(bad)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "invalid.json"
            path.write_text('{"schema_version":"1.0","model_type":"MLP"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_artifact(path)
        approved = self.approve(candidate)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "ambiguous.json"
            payload = json.dumps(approved, sort_keys=True, separators=(",", ":"))
            path.write_text(payload.replace('"approval_state":"APPROVED"',
                                            '"approval_state":"CANDIDATE","approval_state":"APPROVED"'),
                            encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate model artifact field"):
                load_artifact(path)
            path.write_text(payload.replace('"reviewer":"fixture-reviewer"',
                                            '"reviewer":"untrusted","reviewer":"fixture-reviewer"'),
                            encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate model artifact field"):
                load_artifact(path)
        for field, value in (("version", "latest"), ("dataset_hash", "not-sha256"),
                             ("created_at", "yesterday"), ("training_configuration", {"seed": 1})):
            bad = copy.deepcopy(approved)
            bad[field] = value
            with self.assertRaises(ValueError):
                validate_artifact(bad)
        bad = copy.deepcopy(approved)
        bad["approval"]["model_id"] = "different"
        with self.assertRaises(ValueError):
            validate_artifact(bad)
        bad = copy.deepcopy(approved)
        bad["approval"]["receipt"] = {"id": "self-asserted"}
        with self.assertRaises(PermissionError):
            self.fabric().register(bad)
        bad = copy.deepcopy(approved)
        bad["input_schema"]["features"] = ["different"]
        with self.assertRaises(ValueError):
            validate_artifact(bad)
        with self.assertRaises(PermissionError):
            MLPCapabilityFabric().register(approved)
        with self.assertRaises(ValueError):
            approve_candidate(candidate, reviewer="a12", requesting_agent_id="a12",
                              rationale="Self review", receipt={"id": "independent-fixture-review"},
                              verify_approval=self.verify_approval)
        with self.assertRaises(ValueError):
            train_candidate(MLPConfig("regression", ("x",), hidden_layers=(64, 64, 64),
                                      epochs=2000), self.regression_rows,
                            self.regression_labels, dataset_reference="fixture:budget")


    def test_dense_training_budget_includes_baseline_backprop_and_evaluation(self):
        config = MLPConfig("regression", ("x", "y"), hidden_layers=(3,), epochs=2)
        # W=9, propagated=3, tanh derivative=6, biases=4: 31 multiplications/row.
        # 12*2*31 + 8*9 + 200*12*5 + 4*2 = 12824.
        estimate = mlp_fabric._training_dense_multiplies(config, 12, 4, 4)
        self.assertEqual(estimate, 12824)
        relu = MLPConfig("regression", ("x", "y"), hidden_layers=(3,), activation="relu", epochs=2)
        self.assertEqual(mlp_fabric._training_dense_multiplies(relu, 12, 4, 4), 12752)
        rows = [{"x": float(i), "y": float(i % 3)} for i in range(20)]
        labels = [row["x"] for row in rows]
        with patch.object(mlp_fabric, "MAX_TRAIN_MULTIPLIES", estimate - 1), patch.object(
            mlp_fabric, "_preprocess_fit"
        ) as fit:
            with self.assertRaisesRegex(ValueError, "training compute budget exceeded"):
                train_candidate(config, rows, labels, dataset_reference="fixture:dense-budget")
            fit.assert_not_called()
        with patch.object(mlp_fabric, "MAX_TRAIN_MULTIPLIES", estimate):
            candidate = train_candidate(config, rows, labels, dataset_reference="fixture:dense-budget")
            self.assertEqual(candidate["approval_state"], "CANDIDATE")

    def test_tiny_calibration_preserves_historical_candidate_identity(self):
        from scripts.benchmark_tiny_calibration import TRAIN, combine

        rows, labels = combine(TRAIN)
        config = MLPConfig("regression", ("reading",), hidden_layers=(1,), seed=19, epochs=250)
        candidate = train_candidate(config, rows, labels, dataset_reference="fictional:grouped-sensor-calibration-v1")
        self.assertEqual(
            candidate["model_artifact_hash"],
            "674d1565485c2388764d052d6b781232c87950f65b1df65bae4c88b3152c806a",
        )
        largest = MLPConfig("regression", ("reading",), hidden_layers=(8,), seed=19, epochs=250)
        self.assertLessEqual(
            mlp_fabric._training_dense_multiplies(largest, 115, 38, 39),
            mlp_fabric.MAX_TRAIN_MULTIPLIES,
        )


if __name__ == "__main__":
    unittest.main()
