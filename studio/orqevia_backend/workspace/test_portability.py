import json
from pathlib import Path
from django.contrib.auth import get_user_model
from django.test import TestCase, Client, override_settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from .models import Application
from .preview import scope
from .validation import validate
from django.db import transaction


@override_settings(ORQEVIA_WORKSPACE_PREVIEW=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PortableApplicationTests(TestCase):
    def test_shared_javascript_fixture_matches_django_export(self):
        fixture_path = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "orqevia-portable-inventory-v1.json"
        fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
        payload = validate(fixture)
        self.assertEqual(payload, {"spec": fixture["spec"], "records": fixture["records"]})
        user = get_user_model().objects.create_user(username="portable-fixture")
        self.client.force_login(user)
        with transaction.atomic():
            scope(user)
            Application.objects.create(owner_id=user.pk, application_id="portable-fixture", payload=payload)
        response = self.client.get(reverse("oq-preview-export", args=["portable-fixture"]), secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), fixture)
        self.assertNotIn("owner_id", response.json())

    def test_browser_import_is_a_new_owner_scoped_copy(self):
        raw = (
            Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "orqevia-portable-inventory-v1.json"
        ).read_bytes()
        fixture = json.loads(raw)
        fixture["owner_id"] = "forged-owner"
        fixture["execution"] = "authorized"
        raw = json.dumps(fixture).encode("utf-8")
        user = get_user_model().objects.create_user(username="import-owner")
        other = get_user_model().objects.create_user(username="import-other")
        client = Client(enforce_csrf_checks=True)
        home = reverse("oq-preview-home")
        client.force_login(user)
        self.assertContains(client.get(home, secure=True), "Import as new application")

        def upload(data):
            return {"operation": "import", "application_file": SimpleUploadedFile("application.json", data)}

        self.assertEqual(client.post(home, upload(raw), secure=True).status_code, 403)

        def post(data):
            return client.post(
                home,
                upload(data),
                secure=True,
                HTTP_ORIGIN="https://testserver",
                HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            )

        first = post(raw)
        self.assertEqual(first.status_code, 302)
        second = post(raw)
        self.assertEqual(second.status_code, 302)
        self.assertNotEqual(first.url, second.url)
        app_id = first.url.rstrip("/").split("/")[-1]
        export_url = reverse("oq-preview-export", args=[app_id])
        exported = client.get(export_url, secure=True)
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(exported.json(), {k: fixture[k] for k in ("schema", "spec", "records")})
        self.assertEqual(post(b'{"schema":"invalid"}').status_code, 400)
        self.assertEqual(post(b"x" * (512 * 1024 + 1)).status_code, 400)
        with transaction.atomic():
            scope(user)
            self.assertEqual(Application.objects.filter(owner_id=user.pk).count(), 2)
        client.force_login(other)
        self.assertEqual(client.get(export_url, secure=True).status_code, 404)

    def test_validation_scalar_parity_and_legacy_import(self):
        from .validation import import_application

        raw = (
            Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "orqevia-portable-inventory-v1.json"
        ).read_bytes()
        fixture = json.loads(raw)
        fixture["spec"]["title"] = "\ufeff库存\u00a0"
        fixture["records"][0]["quantity"] = 12.0
        fixture["spec"]["version"] = 1.0
        payload = import_application(json.dumps(fixture).encode())
        self.assertEqual(payload["spec"]["title"], "库存")
        self.assertIs(type(payload["records"][0]["quantity"]), int)
        self.assertEqual(
            import_application(json.dumps({"format": "orqevia-application-v1", "application": payload}).encode()),
            payload,
        )
        for invalid in (True, 1.5, -1, 1000000001):
            fixture["records"][0]["quantity"] = invalid
            with self.assertRaises(ValueError):
                import_application(json.dumps(fixture).encode())
        fixture["records"][0]["quantity"] = 12
        for invalid in ("\x00", "\ud800"):
            fixture["records"][0]["name"] = "unsafe" + invalid
            with self.assertRaises((ValueError, UnicodeError)):
                import_application(json.dumps(fixture).encode())

    def test_scaffold_disabled_and_owner_boundary(self):
        user = get_user_model().objects.create_user(username="scaffold-owner")
        other = get_user_model().objects.create_user(username="scaffold-other")
        fixture = json.loads(
            (
                Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "orqevia-portable-inventory-v1.json"
            ).read_bytes()
        )
        with transaction.atomic():
            scope(user)
            Application.objects.create(owner_id=user.pk, application_id="scaffold-fixture", payload=validate(fixture))
        url = reverse("oq-preview-scaffold", args=["scaffold-fixture"])
        self.assertEqual(self.client.post(url, secure=True).status_code, 302)
        self.client.force_login(other)
        self.assertEqual(self.client.post(url, secure=True).status_code, 404)
        self.client.force_login(user)
        self.assertEqual(self.client.get(url, secure=True).status_code, 405)
        self.assertEqual(self.client.post(url, secure=True).status_code, 503)

    @override_settings(ORQEVIA_SCAFFOLD_PREVIEW=True)
    def test_exact_canonical_scaffold_download(self):
        import hashlib
        import io
        import os
        import zipfile
        from .lifecycle import scaffold_module, SCAFFOLD_REVISION

        generator = scaffold_module()
        if generator is None and os.environ.get("ORQEVIA_REQUIRE_CANONICAL_SCAFFOLD") != "1":
            self.skipTest("Canonical source package is not installed")
        self.assertIsNotNone(generator, "Required canonical source package missing or mismatched")
        user = get_user_model().objects.create_user(username="source-candidate-owner")
        fixture = json.loads(
            (
                Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "orqevia-portable-inventory-v1.json"
            ).read_bytes()
        )
        with transaction.atomic():
            scope(user)
            Application.objects.create(owner_id=user.pk, application_id="source-candidate", payload=validate(fixture))
        self.client.force_login(user)
        url = reverse("oq-preview-scaffold", args=["source-candidate"])
        response = self.client.post(url, secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/zip")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            manifest = json.loads(archive.read("ORQEVIA-SOURCE-CANDIDATE.json"))
            self.assertEqual(manifest["canonical_revision"], SCAFFOLD_REVISION)
            self.assertFalse(manifest["execution_performed"])
            self.assertFalse(manifest["application_records_included"])
            for name, digest in manifest["artifact"]["files"].items():
                self.assertEqual(hashlib.sha256(archive.read(name)).hexdigest(), digest)
            self.assertEqual(manifest["classification"], "OFFLINE_INVENTORY_CANDIDATE_NOT_DEPLOYED_OR_EXECUTED")
            self.assertEqual(json.loads(archive.read("config/app.json")), validate(fixture)["spec"])
            self.assertEqual(set(manifest["artifact"]["files"]), {"config/app.json", "inventory.py", "README.md"})
            self.assertNotIn("示例", archive.read("config/app.json").decode())
        with transaction.atomic():
            scope(user)
            self.assertEqual(Application.objects.get(owner_id=user.pk, application_id="source-candidate").revision, 1)

    def test_intelligence_source_catalog_never_claims_live_availability(self):
        import os
        from unittest.mock import patch
        from .preview import intelligence_catalog

        user = get_user_model().objects.create_user(username="catalog-owner")
        self.client.force_login(user)
        home = reverse("oq-preview-home")
        with patch("workspace.preview.intelligence_catalog", return_value=None):
            response = self.client.get(home, secure=True)
            self.assertContains(response, "Canonical source catalog unavailable.")
            self.assertContains(response, "Live intelligence services: unverified.")
        if os.environ.get("ORQEVIA_REQUIRE_CANONICAL_SCAFFOLD") == "1":
            self.assertEqual(
                intelligence_catalog(),
                {
                    "agent_identities": 21,
                    "owned_responsibilities": 29,
                    "fabric_contracts": 36,
                    "academy_rooms": 10,
                },
            )
            response = self.client.get(home, secure=True)
            self.assertContains(response, "21 agent identities")
            self.assertContains(response, "36 Fabric contracts")
            self.assertContains(response, "10 Academy rooms")
            self.assertContains(response, "Live intelligence services: unverified.")
            self.assertNotContains(response, "ORQEVIA_SPINE_TOKEN")
