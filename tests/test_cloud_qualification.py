import unittest

from labs.csd.infrastructure.cloud_qualification import reboot_check, target_check


class CloudQualificationTests(unittest.TestCase):
    def test_cloud_targets(self):
        for cloud, region, account, identity in (
            (
                "azure-global",
                "southeastasia",
                "10000000-0000-4000-8000-000000000001",
                {"environmentName": "AzureCloud", "id": "10000000-0000-4000-8000-000000000001", "state": "Enabled"},
            ),
            (
                "azure-china",
                "chinanorth3",
                "10000000-0000-4000-8000-000000000001",
                {
                    "environmentName": "AzureChinaCloud",
                    "id": "10000000-0000-4000-8000-000000000001",
                    "state": "Enabled",
                },
            ),
            (
                "aws-global",
                "ap-southeast-1",
                "123456789012",
                {"Account": "123456789012", "Arn": "arn:aws:sts::123456789012:assumed-role/lab/session"},
            ),
            (
                "aws-china",
                "cn-north-1",
                "123456789012",
                {"Account": "123456789012", "Arn": "arn:aws-cn:sts::123456789012:assumed-role/lab/session"},
            ),
        ):
            with self.subTest(cloud=cloud):
                approved = {
                    "cloud": cloud,
                    "region": region,
                    "account": account,
                    "scope": "isolated-qualification",
                    "monthly_limit_minor": 5000,
                    "currency": "CNY",
                }
                observed = {"region": region, "identity": identity}
                result = target_check(approved, observed)
                self.assertEqual(result["status"], "PASS")
                self.assertFalse(result["deployment_authorized"])
                self.assertFalse(result["budget_enforced"])
                self.assertNotIn(account, str(result))
                for bad in (
                    {**approved, "scope": "production"},
                    {**approved, "monthly_limit_minor": True},
                    {**approved, "monthly_limit_minor": 0},
                    {**approved, "account": "wrong"},
                ):
                    with self.assertRaises(ValueError):
                        target_check(bad, observed)
                with self.assertRaises(ValueError):
                    target_check(approved, {**observed, "region": "other"})
                changed = dict(identity)
                if cloud.startswith("azure"):
                    changed["environmentName"] = "AzureChinaCloud" if cloud == "azure-global" else "AzureCloud"
                else:
                    changed["Arn"] = (
                        changed["Arn"].replace("arn:aws-cn:", "arn:aws:")
                        if cloud == "aws-china"
                        else changed["Arn"].replace("arn:aws:", "arn:aws-cn:")
                    )
                with self.assertRaises(ValueError):
                    target_check(approved, {**observed, "identity": changed})

    def test_aws_root_and_malformed_principals_are_rejected(self):
        account = "123456789012"
        for cloud, partition, region in (
            ("aws-global", "aws", "ap-southeast-1"),
            ("aws-china", "aws-cn", "cn-north-1"),
        ):
            approved = {"cloud": cloud, "account": account, "region": region,
                        "scope": "isolated-qualification", "monthly_limit_minor": 5000, "currency": "USD"}
            for arn in (
                f"arn:{partition}:iam::{account}:root",
                f"arn:{partition}:iam::{account}:role/lab",
                f"arn:{partition}:sts::{account}:assumed-role/lab/",
                f"arn:{partition}:sts::{account}:federated-user/lab",
                f"arn:{partition}:iam:region:{account}:user/lab",
            ):
                with self.subTest(arn=arn), self.assertRaises(ValueError):
                    target_check(approved, {"region": region, "identity": {"Account": account, "Arn": arn}})
            for arn in (
                f"arn:{partition}:iam::{account}:user/lab",
                f"arn:{partition}:iam::{account}:user/qualification/lab",
                f"arn:{partition}:sts::{account}:assumed-role/lab/session",
            ):
                with self.subTest(arn=arn):
                    result = target_check(approved, {"region": region, "identity": {"Account": account, "Arn": arn}})
                    self.assertEqual(result["status"], "PASS")
                    self.assertFalse(result["deployment_authorized"])

    def test_alibaba_targets(self):
        account = "1234567890123456"
        user = {"AccountId": account, "Arn": f"acs:ram::{account}:user/lab", "PrincipalId": "10001"}
        role = {"AccountId": account, "Arn": f"acs:sts::{account}:assumed-role/lab/session", "PrincipalId": "10002:session"}
        for cloud, region in (("alibaba-overseas", "cn-hongkong"),
                              ("alibaba-overseas", "ap-southeast-1"),
                              ("alibaba-mainland", "cn-wuhan-lr")):
            approved = {"cloud": cloud, "account": account, "region": region,
                        "scope": "isolated-qualification", "monthly_limit_minor": 5000, "currency": "USD"}
            for identity in (user, role):
                with self.subTest(cloud=cloud, region=region, arn=identity["Arn"]):
                    observed = {"region": region, "identity": identity}
                    result = target_check(approved, observed)
                    self.assertEqual(result["status"], "PASS")
                    self.assertEqual(result["scope"], "metadata-match-only")
                    self.assertFalse(result["deployment_authorized"])
                    self.assertFalse(result["budget_enforced"])
                    self.assertNotIn(account, str(result))
                    for mutation in (
                        {"AccountId": "0000000000000000"},
                        {"Arn": f"acs:ram::{account}:root"},
                        {"Arn": "acs:ram::0000000000000000:user/lab"},
                        {"Arn": f"acs:sts::{account}:assumed-role/lab/"},
                        {"Arn": f"acs:ram::{account}:user/lab user"},
                        {"PrincipalId": ""},
                        {"PrincipalId": None},
                    ):
                        with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                            target_check(approved, {**observed, "identity": {**identity, **mutation}})
                    for bad in ({"scope": "production"}, {"monthly_limit_minor": 0},
                                {"monthly_limit_minor": True}, {"account": "123456789012"}):
                        with self.assertRaises(ValueError):
                            target_check({**approved, **bad}, observed)
                    with self.assertRaises(ValueError):
                        target_check(approved, {**observed, "region": "cn-beijing"})
                    wrong_cloud = "alibaba-mainland" if cloud == "alibaba-overseas" else "alibaba-overseas"
                    with self.assertRaises(ValueError):
                        target_check({**approved, "cloud": wrong_cloud}, observed)
                    with self.assertRaises(ValueError):
                        target_check({**approved, "region": "cn-beijing"},
                                     {**observed, "region": "cn-beijing"})

    def test_reboot_evidence(self):
        first = {
            "host_id_sha256": "d" * 64,
            "invocation_id": "e" * 32,
            "boot_id": "20000000-0000-4000-8000-000000000001",
            "revision": "a" * 40,
            "receipt_sha256": "b" * 64,
            "uid": 1001,
            "service_active": True,
            "replay": False,
        }
        second = {**first, "boot_id": "20000000-0000-4000-8000-000000000002",
                  "invocation_id": "f" * 32, "replay": True}
        self.assertEqual(reboot_check(first, second)["status"], "PASS")
        self.assertFalse(reboot_check(first, second)["independent_attestation"])
        for field in ("host_id_sha256", "invocation_id"):
            missing = dict(second)
            del missing[field]
            with self.assertRaises(ValueError):
                reboot_check(first, missing)
        for mutation in (
            {"boot_id": first["boot_id"]},
            {"host_id_sha256": "c" * 64},
            {"host_id_sha256": "0" * 64},
            {"invocation_id": first["invocation_id"]},
            {"invocation_id": "0" * 32},
            {"revision": "c" * 40},
            {"receipt_sha256": "c" * 64},
            {"uid": 0},
            {"uid": 1002},
            {"service_active": False},
            {"replay": False},
            {"boot_id": "invalid"},
        ):
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                reboot_check(first, {**second, **mutation})


if __name__ == "__main__":
    unittest.main()
