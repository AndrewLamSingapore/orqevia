import unittest
from unittest.mock import patch

from qualification.cn003.local_authority import AUDIENCE, ISSUER, TENANT, AuthorizationDenied, LocalAuthority

CONTEXT = {"issuer": ISSUER, "audience": AUDIENCE, "tenant": TENANT}
REQUEST = b'{"operation":"unstuff","container_size":"40ft","cartons":800,"skus":20,"crew_size":4,"special_handling":true}'


class LocalAuthorityTests(unittest.TestCase):
    def setUp(self):
        self.authority = LocalAuthority()
        self.token = self.authority.provision("fixture-operator")

    def test_valid_scope_reaches_actual_reference(self):
        with patch("socket.socket", side_effect=AssertionError("network forbidden")):
            result = self.authority.dispatch(self.token, REQUEST, **CONTEXT)
        self.assertEqual(result["authorization"]["subject"], "fixture-operator")
        self.assertEqual(result["execution"]["checks"]["receipt"]["verdict"], "VALID")
        self.assertEqual(result["execution"]["result"]["estimated_worker_hours"], "17.750")
        self.assertNotIn(self.token, str(self.authority.audit_snapshot()))

    def test_negative_scope_and_role_never_dispatch(self):
        viewer = self.authority.provision("fixture-viewer")
        cases = [
            (viewer, CONTEXT),
            ("x" * 43, CONTEXT),
            ("", CONTEXT),
            (self.token, {**CONTEXT, "issuer": "owner"}),
            (self.token, {**CONTEXT, "audience": "other"}),
            (self.token, {**CONTEXT, "tenant": "other"}),
        ]
        with patch("qualification.cn003.local_authority.execute") as execute:
            for token, context in cases:
                with self.subTest(context=context), self.assertRaises(AuthorizationDenied):
                    self.authority.dispatch(token, REQUEST, **context)
            execute.assert_not_called()
        self.assertEqual(len(self.authority.audit_snapshot()), len(cases))

    def test_revocation_expiry_and_restart(self):
        self.authority.revoke(self.token)
        with patch("qualification.cn003.local_authority.execute") as execute:
            with self.assertRaises(AuthorizationDenied):
                self.authority.dispatch(self.token, REQUEST, **CONTEXT)
            with patch("qualification.cn003.local_authority.time.monotonic", return_value=10):
                token = self.authority.provision("fixture-operator", 1)
            with patch("qualification.cn003.local_authority.time.monotonic", return_value=11):
                with self.assertRaises(AuthorizationDenied):
                    self.authority.dispatch(token, REQUEST, **CONTEXT)
            with self.assertRaises(AuthorizationDenied):
                LocalAuthority().dispatch(token, REQUEST, **CONTEXT)
            execute.assert_not_called()

    def test_untrusted_principal_cannot_be_provisioned(self):
        for name in ("owner", "admin", "other-tenant"):
            with self.assertRaises(AuthorizationDenied):
                self.authority.provision(name)

    def test_rejected_workload_has_no_success_audit(self):
        with self.assertRaises(ValueError):
            self.authority.dispatch(self.token, b"{}", **CONTEXT)
        self.assertEqual(self.authority.audit_snapshot()[-1]["outcome"], "EXECUTION_FAILED")


if __name__ == "__main__":
    unittest.main()
