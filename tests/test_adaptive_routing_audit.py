"""Regression tests for multilingual advisory task classification."""

import unittest

from app.hyper_inference.router import AdaptiveInferenceRouter, classify_task, classify_tasks


class AdaptiveRoutingAuditTests(unittest.TestCase):
    def test_unrecognized_task_is_not_deduction(self):
        self.assertEqual(classify_task("hello there"), "unknown")

    def test_word_boundaries_avoid_false_matches(self):
        self.assertEqual(classify_task("safetyphrase nearshore mapmaker"), "unknown")

    def test_chinese_forecast(self):
        self.assertEqual(classify_task("预测未来的概率"), "forecast")

    def test_combined_chinese_and_english_capabilities(self):
        labels = classify_tasks("Compare options and 预测风险")
        self.assertEqual(set(labels), {"comparison", "forecast", "risk"})

    def test_temporal_and_counterfactual_classes(self):
        self.assertEqual(classify_task("建立时间线"), "temporal")
        self.assertEqual(classify_task("counterfactual analysis"), "counterfactual")

    def test_unknown_routes_do_not_invoke_proxies(self):
        result = AdaptiveInferenceRouter().route(objective="hello there", agent_id="a01")
        self.assertEqual(result.task_class, "unknown")
        self.assertEqual(result.required_capabilities, ())
        self.assertEqual(result.receipts, ())
        self.assertTrue(result.escalation["required"])

    def test_combined_route_preserves_all_capabilities(self):
        result = AdaptiveInferenceRouter().route(objective="Compare and forecast", agent_id="a01")
        self.assertEqual(set(result.conclusion["task_classes"]), {"comparison", "forecast"})
        self.assertIn("belief_update", result.required_capabilities)
        self.assertIn("similarity", result.required_capabilities)
        self.assertTrue(result.escalation["required"])

    def test_parallel_budget_and_complexity_validation(self):
        with self.assertRaises(ValueError):
            AdaptiveInferenceRouter(max_parallel=9)
        with self.assertRaises(ValueError):
            AdaptiveInferenceRouter().route(objective="predict", agent_id="a01", complexity="unbounded")


if __name__ == "__main__":
    unittest.main()
