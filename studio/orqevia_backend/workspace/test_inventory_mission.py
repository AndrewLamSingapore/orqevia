"""One synthetic inventory mission across the existing Studio interfaces.

This qualifies declarative application lifecycle and source delivery boundaries,
including a fixed offline inventory executable; not AI reasoning or arbitrary code execution.
"""

import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .lifecycle import SCAFFOLD_BLOB, SCAFFOLD_REVISION, scaffold_module


@override_settings(
    ORQEVIA_WORKSPACE_PREVIEW=True,
    ORQEVIA_SCAFFOLD_PREVIEW=True,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
class InventoryMissionAcceptanceTests(TestCase):
    def test_inventory_journey_edit_recover_portable_delivery(self):
        password = "Synthetic-Inventory-Qz39-passphrase!"
        owner = get_user_model().objects.create_user(username="mission-owner", password=password)
        other = get_user_model().objects.create_user(username="mission-other", password=password)
        a = Client(enforce_csrf_checks=True)
        b = Client(enforce_csrf_checks=True)
        home = reverse("oq-preview-home")
        login_url = reverse("oq-preview-login")

        def get(client, url):
            return client.get(url, secure=True)

        def post(client, url, data):
            return client.post(
                url,
                data,
                secure=True,
                HTTP_ORIGIN="https://testserver",
                HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            )

        for client, user in ((a, owner), (b, other)):
            self.assertEqual(get(client, login_url).status_code, 200)
            self.assertEqual(
                post(
                    client,
                    login_url,
                    {
                        "username": user.username,
                        "password": password,
                    },
                ).status_code,
                302,
            )
            self.assertEqual(get(client, home).status_code, 200)

        title = "Inventory mission 库存"
        self.assertEqual(
            post(
                a,
                home,
                {
                    "title": title,
                    "template": "inventory",
                },
            ).status_code,
            302,
        )
        app_id = get(a, home).context["cards"][0]["id"]
        detail = reverse("oq-preview-detail", args=[app_id])
        create = reverse("oq-preview-record-new", args=[app_id])
        export = reverse("oq-preview-export", args=[app_id])
        history = reverse("oq-preview-history", args=[app_id])
        source = reverse("oq-preview-scaffold", args=[app_id])

        self.assertEqual(get(b, detail).status_code, 404)
        self.assertEqual(get(b, export).status_code, 404)
        self.assertEqual(post(b, source, {}).status_code, 404)
        row = get(a, detail).context["application"]
        data = {
            "generation": str(row.generation),
            "revision": 1,
            "name": "Synthetic private inventory part 92371",
            "quantity": 4,
            "minimum": 5,
            "operation": "save",
        }
        self.assertEqual(a.post(create, data, secure=True).status_code, 403)
        self.assertEqual(post(a, create, {**data, "quantity": -1}).status_code, 400)
        self.assertEqual(post(a, create, data).status_code, 302)
        self.assertEqual(post(a, create, data).status_code, 409)
        first = get(a, export).json()
        record = first["records"][0]
        self.assertEqual((record["quantity"], record["minimum"]), (4, 5))
        edit = reverse("oq-preview-record-edit", args=[app_id, record["id"]])
        self.assertEqual(post(a, edit, {**data, "revision": 2, "quantity": 12}).status_code, 302)
        self.assertEqual(get(a, export).json()["records"][0]["quantity"], 12)
        restore = {
            "generation": data["generation"],
            "revision": 3,
            "target": 2,
            "confirm": "on",
        }
        self.assertEqual(post(b, history, restore).status_code, 404)
        self.assertEqual(post(a, history, {**restore, "revision": 2}).status_code, 409)
        self.assertEqual(post(a, history, restore).status_code, 302)
        self.assertEqual(get(a, detail).context["application"].revision, 4)
        delivered = get(a, export)
        self.assertEqual(delivered.json(), first)

        # Intentional portable transfer creates a new owner-scoped copy, never
        # grants access to the original or shares its generation.
        imported = post(
            b,
            home,
            {
                "operation": "import",
                "application_file": SimpleUploadedFile("inventory.json", delivered.content),
            },
        )
        self.assertEqual(imported.status_code, 302)
        imported_id = imported.url.rstrip("/").split("/")[-1]
        self.assertNotEqual(imported_id, app_id)
        imported_export = reverse("oq-preview-export", args=[imported_id])
        self.assertEqual(get(b, imported_export).json(), first)
        self.assertEqual(get(a, imported_export).status_code, 404)
        self.assertEqual(get(b, export).status_code, 404)
        imported_row = get(b, imported.url).context["application"]
        self.assertNotEqual(str(imported_row.generation), data["generation"])
        self.assertEqual(imported_row.revision, 1)

        # Source delivery excludes records; execute only the pinned synthetic candidate in CI.
        bundle = post(a, source, {})
        if scaffold_module() is None and os.environ.get("ORQEVIA_REQUIRE_CANONICAL_SCAFFOLD") != "1":
            self.assertEqual(bundle.status_code, 503)
        else:
            self.assertEqual(bundle.status_code, 200)
            self.assertEqual(bundle["Content-Type"], "application/zip")
            with zipfile.ZipFile(io.BytesIO(bundle.content)) as archive:
                manifest = json.loads(archive.read("ORQEVIA-SOURCE-CANDIDATE.json"))
                self.assertEqual(manifest["canonical_revision"], SCAFFOLD_REVISION)
                self.assertEqual(manifest["canonical_blob"], SCAFFOLD_BLOB)
                self.assertEqual(manifest["classification"], "OFFLINE_INVENTORY_CANDIDATE_NOT_DEPLOYED_OR_EXECUTED")
                self.assertFalse(manifest["execution_performed"])
                self.assertFalse(manifest["application_records_included"])
                files = manifest["artifact"]["files"]
                self.assertEqual(set(archive.namelist()), set(files) | {"ORQEVIA-SOURCE-CANDIDATE.json"})
                for name, digest in files.items():
                    raw = archive.read(name)
                    self.assertEqual(hashlib.sha256(raw).hexdigest(), digest)
                    self.assertNotIn(record["name"].encode("utf-8"), raw)
                self.assertEqual(set(files), {"inventory.py", "config/app.json", "README.md"})
                self.assertEqual(json.loads(archive.read("config/app.json")), first["spec"])
                with tempfile.TemporaryDirectory(prefix="orqevia-inventory-ci-") as directory:
                    root = Path(directory)
                    for name in files:
                        target = root / name
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(archive.read(name))
                    local_data = root / "inventory.json"
                    # Separate, intentional transfer of synthetic data into the delivered app.
                    local_data.write_bytes(delivered.content)

                    def invoke(*args):
                        run = subprocess.run(
                            [sys.executable, "-I", "-B", str(root / "inventory.py"), "--data", str(local_data), *args],
                            cwd=root,
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            timeout=10,
                        )
                        self.assertEqual(run.returncode, 0, run.stderr)
                        return json.loads(run.stdout)

                    self.assertEqual(invoke("metrics"), {"items": 1, "units_on_hand": 4, "low_stock": 1})
                    invoke("update", record["id"], record["name"], "12", "5")
                    self.assertEqual(invoke("metrics"), {"items": 1, "units_on_hand": 12, "low_stock": 0})
                    exported = invoke("export")
                    self.assertEqual(exported["records"][0]["quantity"], 12)
                    returned = post(
                        a,
                        home,
                        {
                            "operation": "import",
                            "application_file": SimpleUploadedFile(
                                "updated.json", json.dumps(exported).encode("utf-8")
                            ),
                        },
                    )
                    self.assertEqual(returned.status_code, 302)
                    returned_id = returned.url.rstrip("/").split("/")[-1]
                    self.assertNotEqual(returned_id, app_id)
                    self.assertEqual(get(a, reverse("oq-preview-export", args=[returned_id])).json(), exported)
                    self.assertEqual(get(b, returned.url).status_code, 404)
        self.assertEqual(get(a, detail).context["application"].revision, 4)
        self.assertEqual(get(a, export).json(), first)
