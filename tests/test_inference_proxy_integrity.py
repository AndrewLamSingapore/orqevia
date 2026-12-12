"""Regression tests for simulated proxy integrity and accounting."""

import unittest

from app.hyper_inference.proxies import ModelProxyRegistry, ProviderSpec, ProxyError, ToolProxyRegistry, ToolSpec


class ProxyIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.proxy = ModelProxyRegistry()
        self.permissions = {"reason.advisory"}
        self.route = self.proxy.route(
            required_capabilities={"logical_validity"},
            agent_permissions=self.permissions,
        )

    def invoke(self, **kwargs):
        return self.proxy.invoke(
            agent_id="a01",
            prompt="fixture",
            route=self.route,
            agent_permissions=self.permissions,
            **kwargs,
        )

    def test_quota_is_limit_not_usage(self):
        self.proxy.set_quota("a01", 3)
        self.assertEqual(self.proxy.usage("a01")["tokens"], 0)
        self.invoke(tokens=2)
        self.invoke(tokens=1)
        with self.assertRaises(ProxyError):
            self.invoke(tokens=1)
        self.assertEqual(self.proxy.usage("a01")["tokens"], 3)

    def test_unlimited_usage_accumulates_without_self_limiting(self):
        self.invoke(tokens=2)
        self.invoke(tokens=3)
        self.assertEqual(self.proxy.usage("a01")["tokens"], 5)

    def test_route_metadata_tampering_is_rejected(self):
        self.route["model"]["permissions"] = ()
        with self.assertRaises(ProxyError):
            self.invoke()

    def test_unknown_provider_cannot_be_invoked(self):
        self.route["provider_id"] = "invented"
        with self.assertRaises(ProxyError):
            self.invoke()

    def test_invalid_usage_inputs_do_not_change_counters(self):
        for kwargs in ({"tokens": -1}, {"tokens": True}, {"timeout_ms": -1}, {"max_retries": 6}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ProxyError):
                self.invoke(**kwargs)
        self.assertEqual(self.proxy.usage("a01")["tokens"], 0)

    def test_empty_capabilities_never_select_provider_or_tools(self):
        with self.assertRaises(ProxyError):
            self.proxy.route(required_capabilities=set(), agent_permissions=self.permissions)
        tools = ToolProxyRegistry([ToolSpec("fixture", ("compute",), ("reason.advisory",))])
        self.assertEqual(tools.discover(capabilities=set(), agent_permissions=self.permissions), [])

    def test_explicit_empty_provider_registry_has_no_defaults(self):
        proxy = ModelProxyRegistry([])
        with self.assertRaises(ProxyError):
            proxy.route(required_capabilities={"logical_validity"}, agent_permissions=self.permissions)

    def test_nested_route_metadata_does_not_modify_registry(self):
        proxy = ModelProxyRegistry(
            [
                ProviderSpec(
                    "fixture",
                    {"m": {"capabilities": ["compute"], "permissions": ["reason.advisory"]}},
                )
            ]
        )
        route = proxy.route(required_capabilities={"compute"}, agent_permissions=self.permissions)
        route["model"]["permissions"].clear()
        with self.assertRaises(ProxyError):
            proxy.invoke(agent_id="a01", prompt="fixture", route=route, agent_permissions=set())

    def test_receipts_explicitly_disclaim_external_execution(self):
        receipt = self.invoke().as_dict()
        self.assertEqual(receipt["evidence_kind"], "synthetic_proxy")
        self.assertFalse(receipt["external_execution_verified"])
        tool = ToolProxyRegistry([ToolSpec("fixture", ("compute",), ("reason.advisory",))])
        tool_receipt = tool.invoke(
            agent_id="a01", tool_id="fixture", params={}, agent_permissions=self.permissions
        ).as_dict()
        self.assertEqual(tool_receipt["evidence_kind"], "synthetic_proxy")
        self.assertFalse(tool_receipt["external_execution_verified"])


if __name__ == "__main__":
    unittest.main()
