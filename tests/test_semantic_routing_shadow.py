"""Offline regression tests for opt-in semantic shadow classification."""

import json
import unittest
from types import SimpleNamespace

from app.hyper_inference.router import AdaptiveInferenceRouter
from app.hyper_inference.semantic_classification import LocalSemanticClassifier


class StubGateway:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def local(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.response, Exception):
            raise self.response
        return SimpleNamespace(text=self.response)


class SemanticRoutingShadowTests(unittest.TestCase):
    def test_valid_multilabel_proposal(self):
        gateway = StubGateway(json.dumps({"labels": ["forecast", "risk"]}))
        result = LocalSemanticClassifier(gateway).classify(
            "Estimate the chances of a breakdown",
            allowed_labels=("forecast", "risk"),
            task_id="fixture",
        )
        self.assertEqual(result["labels"], ["forecast", "risk"])
        self.assertEqual(gateway.calls[0]["timeout"], 20.0)

    def test_invalid_schema_or_unknown_label_abstains(self):
        for response in (
            '{"labels":["admin"]}',
            '{"labels":["risk"],"permissions":["write"]}',
            '{"labels":["risk","risk"]}',
            "not JSON",
            '{"labels":[true]}',
            '{"labels":["admin"],"labels":["risk"]}',
            '{"labels":[NaN],"labels":["risk"]}',
        ):
            with self.subTest(response=response):
                result = LocalSemanticClassifier(StubGateway(response)).classify(
                    "classify", allowed_labels=("risk",), task_id="fixture"
                )
                self.assertEqual(result["status"], "abstained")
                self.assertEqual(result["labels"], [])

    def test_malformed_taxonomy_never_reaches_model(self):
        for taxonomy in (
            "risk", {"risk"}, {"risk": True}, (), ("risk", "risk"), ("",),
            (" padded",), ("risk\n",), ("x" * 65,), (True,), (["risk"],),
            tuple(str(i) for i in range(33)), None,
        ):
            with self.subTest(taxonomy=taxonomy):
                gateway = StubGateway('{"labels":["risk"]}')
                result = LocalSemanticClassifier(gateway).classify(
                    "classify", allowed_labels=taxonomy, task_id="fixture"
                )
                self.assertEqual(result, {
                    "status": "abstained", "labels": [], "reason": "invalid_taxonomy",
                })
                self.assertEqual(gateway.calls, [])

    def test_valid_empty_proposal_remains_distinct_from_contract_failure(self):
        gateway = StubGateway('{"labels":[]}')
        result = LocalSemanticClassifier(gateway).classify(
            "classify", allowed_labels=("risk",), task_id="fixture"
        )
        self.assertEqual(result, {
            "status": "abstained", "labels": [], "reason": "model_proposal_only",
        })
        self.assertEqual(len(gateway.calls), 1)

    def test_gateway_failure_abstains_without_fallback(self):
        gateway = StubGateway(RuntimeError("unavailable"))
        result = LocalSemanticClassifier(gateway).classify("classify", allowed_labels=("risk",), task_id="fixture")
        self.assertEqual(result["status"], "abstained")
        self.assertEqual(len(gateway.calls), 1)

    def test_overlong_objective_never_reaches_model(self):
        gateway = StubGateway('{"labels":["risk"]}')
        result = LocalSemanticClassifier(gateway).classify("x" * 4097, allowed_labels=("risk",), task_id="fixture")
        self.assertEqual(result["status"], "abstained")
        self.assertEqual(gateway.calls, [])

    def test_shadow_disagreement_does_not_change_routing(self):
        gateway = StubGateway('{"labels":["risk"]}')
        router = AdaptiveInferenceRouter(semantic_classifier=LocalSemanticClassifier(gateway))
        result = router.route(objective="compare options", agent_id="a01")
        self.assertEqual(result.task_class, "comparison")
        self.assertEqual(result.required_capabilities, ("similarity", "structure_mapping"))
        self.assertFalse(result.conclusion["semantic_shadow"]["affects_routing"])
        self.assertFalse(result.conclusion["semantic_shadow"]["agrees_with_lexical"])

    def test_explicit_empty_permissions_prevent_model_call(self):
        gateway = StubGateway('{"labels":["risk"]}')
        router = AdaptiveInferenceRouter(semantic_classifier=LocalSemanticClassifier(gateway))
        result = router.route(objective="risk", agent_id="a01", agent_permissions=set())
        self.assertEqual(gateway.calls, [])
        self.assertNotIn("semantic_shadow", result.conclusion)

    def test_default_path_has_no_semantic_model_dependency(self):
        result = AdaptiveInferenceRouter().route(objective="compare options", agent_id="a01")
        self.assertNotIn("semantic_shadow", result.conclusion)


if __name__ == "__main__":
    unittest.main()
