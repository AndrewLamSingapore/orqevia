import json
import unittest

from scripts.gateway_config_preflight import check_config


class GatewayConfigPreflightTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "ORQEVIA_SECRET_KEY": "synthetic-only-" + "x" * 50,
            "POSTGRES_DB": "testdb",
            "POSTGRES_USER": "testuser",
            "POSTGRES_PASSWORD": "never-print-synthetic-password",
            "POSTGRES_HOST": "db",
        }

    def test_valid_configuration_shape(self):
        self.assertEqual(check_config(self.env)["status"], "PASS")

    def test_missing_and_blank(self):
        self.env.pop("POSTGRES_HOST")
        self.env["POSTGRES_DB"] = " "
        self.assertEqual(
            {i["variable"] for i in check_config(self.env)["issues"]},
            {"POSTGRES_HOST", "POSTGRES_DB"},
        )

    def test_short_secret_is_rejected(self):
        self.env["ORQEVIA_SECRET_KEY"] = "short-secret"
        self.assertEqual(check_config(self.env)["status"], "FAIL")
        self.assertNotIn("short-secret", json.dumps(check_config(self.env)))

    def test_invalid_ports(self):
        for value in ("0", "65536", "bad", "", "9" * 5000):
            with self.subTest(value=value[:12]):
                self.env["POSTGRES_PORT"] = value
                self.assertEqual(check_config(self.env)["status"], "FAIL")

    def test_no_secret_values_disclosed(self):
        for config in (self.env, {**self.env, "POSTGRES_PORT": "invalid"}):
            report = json.dumps(check_config(config))
            for name in ("ORQEVIA_SECRET_KEY", "POSTGRES_PASSWORD"):
                self.assertNotIn(config[name], report)


if __name__ == "__main__":
    unittest.main()
