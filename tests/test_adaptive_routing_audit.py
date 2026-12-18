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


    def test_ordinary_routing_does_not_execute_simulated_proxies(self):
        from unittest.mock import patch

        router = AdaptiveInferenceRouter()
        with (
            patch.object(router.model_proxy, "route", side_effect=AssertionError("mock model invoked")),
            patch.object(router.tool_proxy, "discover", side_effect=AssertionError("mock tools invoked")),
        ):
            result = router.route(objective="predict probability", agent_id="a01")
        self.assertEqual(result.receipts, ())
        self.assertEqual(result.conclusion["proxy_scope"], "NOT_EXECUTED")
        self.assertFalse(result.executed_external_action)

    def test_research_proxy_opt_in_retains_synthetic_receipt(self):
        from app.hyper_inference.proxies import ProviderSpec, ModelProxyRegistry

        proxy = ModelProxyRegistry([ProviderSpec("fixture", {"reasoner": {
            "capabilities": ("belief_update", "distribution"),
            "permissions": ("reason.advisory",),
        }})])
        result = AdaptiveInferenceRouter(model_proxy=proxy, simulate_proxies=True).route(
            objective="predict probability", agent_id="a01")
        self.assertEqual(len(result.receipts), 1)
        self.assertEqual(result.receipts[0]["evidence_kind"], "synthetic_proxy")
        self.assertFalse(result.receipts[0]["external_execution_verified"])
        self.assertEqual(result.conclusion["proxy_scope"], "SYNTHETIC_RESEARCH_ONLY")

    def test_failed_verifier_is_contained_without_releasing_candidate(self):
        from unittest.mock import patch
        from app.hyper_inference.channels import run_channel

        def fail_verifier(channel, task):
            if channel == "channel.verifier-guided":
                raise RuntimeError("private fixture diagnostic")
            return run_channel(channel, task)

        with patch("app.hyper_inference.router.run_channel", side_effect=fail_verifier):
            result = AdaptiveInferenceRouter().route(objective="predict probability", agent_id="a01")
        self.assertFalse(result.conclusion["verified"])
        self.assertTrue(result.escalation["required"])
        self.assertEqual(result.verification["error"], "RuntimeError")
        self.assertNotIn("private fixture diagnostic", str(result.as_dict()))


    def test_single_direct_channel_avoids_worker_but_verifies(self):
        from unittest.mock import patch
        from app.hyper_inference.channels import run_channel

        router = AdaptiveInferenceRouter(max_parallel=1)
        with (
            patch("app.hyper_inference.router.ThreadPoolExecutor",
                  side_effect=AssertionError("unnecessary pool")),
            patch("app.hyper_inference.router.run_channel", wraps=run_channel) as channel,
        ):
            result = router.route(objective="deduce conclusion", agent_id="a01")
        self.assertEqual([call.args[0] for call in channel.call_args_list],
                         ["channel.direct", "channel.verifier-guided"])
        self.assertEqual(result.receipts, ())
        self.assertFalse(result.executed_external_action)

    def test_single_direct_failure_is_contained(self):
        from unittest.mock import patch
        from app.hyper_inference.channels import run_channel

        def broken(channel_id, task):
            if channel_id == "channel.direct":
                raise RuntimeError("private fixture diagnostic")
            return run_channel(channel_id, task)

        with patch("app.hyper_inference.router.run_channel", side_effect=broken):
            result = AdaptiveInferenceRouter(max_parallel=1).route(
                objective="deduce conclusion", agent_id="a01")
        self.assertEqual(result.channel_results[0]["result"], {"error": "RuntimeError"})
        self.assertFalse(result.conclusion["verified"])
        self.assertTrue(result.escalation["required"])
        self.assertNotIn("private fixture diagnostic", str(result.as_dict()))


def test_paired_advisory_route_equivalence_and_resource_sample(request):
    """Bounded full advisory-route comparison with the former worker path."""
    import json
    import platform
    import statistics
    import time
    from concurrent.futures import ThreadPoolExecutor
    from unittest.mock import patch

    from app.hyper_inference.channels import ChannelResult, run_channel

    def former(generators, task):
        results = []
        with ThreadPoolExecutor(max_workers=len(generators) or 1) as pool:
            futures = {pool.submit(run_channel, channel_id, task): channel_id
                       for channel_id in generators}
            for future, channel_id in futures.items():
                try:
                    results.append(future.result())
                except Exception as exc:
                    results.append(ChannelResult(channel_id, False, {"error": type(exc).__name__}, 0.0))
        return results

    cases = [
        {"objective": "deduce conclusion", "agent_id": "a01"},
        {"objective": "hello there", "agent_id": "a01"},
        {"objective": "forecast probability", "agent_id": "a01"},
        {"objective": "compare options", "agent_id": "a01", "complexity": "high"},
    ]
    router = AdaptiveInferenceRouter()
    current = router._run_generators
    samples = {"former": [], "candidate": []}

    def run(case, implementation):
        with patch.object(router, "_run_generators", side_effect=implementation):
            wall, cpu = time.perf_counter_ns(), time.process_time_ns()
            result = router.route(**case).as_dict()
            measurement = {"wall_ns": time.perf_counter_ns()-wall, "cpu_ns": time.process_time_ns()-cpu}
        result.pop("trace_id")
        assert not result["receipts"] and not result["executed_external_action"]
        return result, measurement

    # Warm both implementations before balanced pairs; never gate on noisy timing.
    for case in cases:
        assert run(case, former)[0] == run(case, current)[0]
    for repeat in range(4):
        for index, case in enumerate(cases):
            order = [("former", former), ("candidate", current)]
            if (repeat+index) % 2:
                order.reverse()
            results = {}
            for name, implementation in order:
                results[name], measurement = run(case, implementation)
                samples[name].append({"case": index, **measurement})
            assert results["former"] == results["candidate"]

    def summary(rows, key):
        values = sorted(row[key] for row in rows)
        return {"p50": statistics.median(values), "p95": values[(95*len(values)+99)//100-1]}

    report = json.dumps({
        "scope": "warm synthetic advisory route; not host or model benchmark",
        "python": platform.python_version(), "machine": platform.machine(),
        "platform": platform.system(), "pairs": 16,
        "model_calls": 0, "external_actions": 0,
        "peak_rss": "not measured per trial",
        "samples": samples,
        "summary_ns": {name: {key: summary(rows, key) for key in ("wall_ns", "cpu_ns")}
                       for name, rows in samples.items()},
    }, sort_keys=True)
    # Canonical CI captures successful test stdout; write through its terminal
    # reporter so the sanitized measurements remain visible in retained job logs.
    reporter = request.config.pluginmanager.get_plugin("terminalreporter")
    if reporter is not None:
        reporter.write_line("ADVISORY_PAIRED_RESOURCE_SAMPLE " + report)
    else:
        print("ADVISORY_PAIRED_RESOURCE_SAMPLE " + report)


if __name__ == "__main__":
    unittest.main()
