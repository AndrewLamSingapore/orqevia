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

    def test_reboot_evidence(self):
        first = {
            "boot_id": "20000000-0000-4000-8000-000000000001",
            "revision": "a" * 40,
            "receipt_sha256": "b" * 64,
            "uid": 1001,
            "service_active": True,
            "replay": False,
        }
        second = {**first, "boot_id": "20000000-0000-4000-8000-000000000002", "replay": True}
        self.assertEqual(reboot_check(first, second)["status"], "PASS")
        self.assertFalse(reboot_check(first, second)["independent_attestation"])
        for mutation in (
            {"boot_id": first["boot_id"]},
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
