from django.contrib.auth import get_user_model
from django.test import TestCase, Client, override_settings
from django.urls import reverse


@override_settings(ORQEVIA_WORKSPACE_PREVIEW=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class RecordAcceptanceTests(TestCase):
    def test_record_lifecycle_and_revision_conflict(self):
        a, b = Client(), Client()
        a.force_login(get_user_model().objects.create_user(username="record-a"))
        b.force_login(get_user_model().objects.create_user(username="record-b"))
        home = reverse("oq-preview-home")
        self.assertEqual(a.post(home, {"title": "Stock", "template": "inventory"}, secure=True).status_code, 302)
        app = a.get(home, secure=True).context["cards"][0]["id"]
        detail = reverse("oq-preview-detail", args=[app])
        create = reverse("oq-preview-record-new", args=[app])
        row = a.get(detail, secure=True).context["application"]
        data = {
            "generation": str(row.generation),
            "revision": row.revision,
            "name": "Synthetic part",
            "quantity": 4,
            "minimum": 2,
            "operation": "save",
        }
        self.assertEqual(b.get(create, secure=True).status_code, 404)
        self.assertEqual(b.post(create, data, secure=True).status_code, 404)
        self.assertEqual(a.post(create, {**data, "quantity": -1}, secure=True).status_code, 400)
        self.assertEqual(a.post(create, data, secure=True).status_code, 302)
        self.assertEqual(a.post(create, data, secure=True).status_code, 409)
        row = a.get(detail, secure=True).context["application"]
        self.assertEqual(row.revision, 2)
        record = row.payload["records"][0]
        edit = reverse("oq-preview-record-edit", args=[app, record["id"]])
        self.assertEqual(b.get(edit, secure=True).status_code, 404)
        self.assertEqual(a.get(edit, secure=True).context["form"].initial["quantity"], 4)
        update = {**data, "revision": 2, "quantity": 7}
        self.assertEqual(a.post(edit, update, secure=True).status_code, 302)
        self.assertEqual(a.post(edit, update, secure=True).status_code, 409)
        row = a.get(detail, secure=True).context["application"]
        self.assertEqual(row.payload["records"][0]["quantity"], 7)
        remove = {**update, "revision": 3, "operation": "delete"}
        self.assertEqual(a.post(edit, remove, secure=True).status_code, 400)
        self.assertEqual(a.post(edit, {**remove, "confirm_delete": "yes"}, secure=True).status_code, 302)
        self.assertEqual(a.get(edit, secure=True).status_code, 404)
        row = a.get(detail, secure=True).context["application"]
        self.assertEqual(row.revision, 4)
        self.assertEqual(row.payload["records"], [])
