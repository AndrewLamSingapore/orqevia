import hashlib
from datetime import datetime, timezone
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from labs.csd.infrastructure.cloud_qualification import (
    reboot_check, target_check, review_signed_bytes, verify_reboot_review,
)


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


    def test_signed_reboot_review_is_scope_bound_and_not_attestation(self):
        signer = Ed25519PrivateKey.generate()
        public = signer.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        policy = {
            "public_key_hex": public.hex(),
            "public_key_sha256": hashlib.sha256(public).hexdigest(),
            "challenge": "c" * 64, "target_sha256": "d" * 64,
            "revision": "a" * 40, "host_id_sha256": "e" * 64,
            "issued_at": "2026-12-13T00:00:00Z", "expires_at": "2026-12-13T02:00:00Z",
        }
        before = {
            "host_id_sha256": policy["host_id_sha256"], "invocation_id": "e" * 32,
            "boot_id": "20000000-0000-4000-8000-000000000001", "revision": policy["revision"],
            "receipt_sha256": "b" * 64, "uid": 1001, "service_active": True, "replay": False,
        }
        after = {**before, "invocation_id": "f" * 32,
                 "boot_id": "20000000-0000-4000-8000-000000000002", "replay": True}
        review = {"challenge": policy["challenge"], "target_sha256": policy["target_sha256"],
                  "reviewed_at": "2026-12-13T00:30:00Z", "before": before, "after": after}

        def signed(value, key=signer):
            return {**value, "signature": key.sign(review_signed_bytes(value)).hex()}

        now = datetime(2026, 12, 13, 1, tzinfo=timezone.utc)
        proof = signed(review)
        result = verify_reboot_review(proof, policy, now=now)
        self.assertTrue(result["review_signature_verified"])
        self.assertFalse(result["independent_attestation"])
        self.assertFalse(result["deployment_authorized"])
        for change in (
            {"challenge": "1" * 64}, {"target_sha256": "1" * 64},
            {"reviewed_at": "2026-12-13T01:01:00Z"},
            {"reviewed_at": "2026-12-12T23:59:00Z"},
            {"after": {**after, "boot_id": before["boot_id"]}},
            {"before": {**before, "revision": "b" * 40}, "after": {**after, "revision": "b" * 40}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                verify_reboot_review(signed({**review, **change}), policy, now=now)
        for bad in (
            {**proof, "before": {**before, "receipt_sha256": "1" * 64},
             "after": {**after, "receipt_sha256": "1" * 64}},
            signed(review, Ed25519PrivateKey.generate()),
            {**proof, "signature": "0" * 128},
            {**proof, "public_key_hex": public.hex()},
        ):
            with self.subTest(bad="invalid proof"), self.assertRaises(ValueError):
                verify_reboot_review(bad, policy, now=now)
        for change in ({"public_key_sha256": "1" * 64}, {"challenge": "1" * 64},
                       {"host_id_sha256": "1" * 64}, {"expires_at": "2026-12-15T02:00:00Z"}):
            with self.subTest(policy_change=change), self.assertRaises(ValueError):
                verify_reboot_review(proof, {**policy, **change}, now=now)
        with self.assertRaises(ValueError):
            verify_reboot_review(proof, policy, now=datetime(2026, 12, 13, 2, tzinfo=timezone.utc))


if __name__ == "__main__":
    unittest.main()
