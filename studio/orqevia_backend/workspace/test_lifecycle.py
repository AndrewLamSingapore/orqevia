from django.contrib.auth import get_user_model
from django.test import TestCase, Client, override_settings
from django.urls import reverse


@override_settings(ORQEVIA_WORKSPACE_PREVIEW=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class LifecycleAcceptanceTests(TestCase):
    def test_owner_lifecycle_and_portable_export(self):
        a = Client()
        b = Client()
        a.force_login(get_user_model().objects.create_user(username="lifecycle-a"))
        b.force_login(get_user_model().objects.create_user(username="lifecycle-b"))
        home = reverse("oq-preview-home")
        self.assertEqual(
            a.post(home, {"title": "Sample inventory", "template": "inventory"}, secure=True).status_code, 302
        )
        card = a.get(home, secure=True).context["cards"][0]
        url = reverse("oq-preview-detail", args=[card["id"]])
        export = reverse("oq-preview-export", args=[card["id"]])
        page = a.get(url, secure=True)
        row = page.context["application"]
        self.assertEqual(b.get(url, secure=True).status_code, 404)
        self.assertEqual(b.get(export, secure=True).status_code, 404)

        def data(action, title=""):
            return {
                "operation": action,
                action + "-action": action,
                action + "-generation": str(row.generation),
                action + "-revision": row.revision,
                action + "-title": title,
            }

        self.assertEqual(b.post(url, data("rename", "Other"), secure=True).status_code, 404)
        response = a.get(export, secure=True)
        self.assertEqual(response.json()["schema"], "orqevia.application.v1")
        self.assertEqual(response.json()["spec"]["title"], "Sample inventory")
        self.assertEqual(response.json()["records"], [])
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertNotIn("owner_id", response.json())
        self.assertEqual(a.post(url, data("rename", "Renamed"), secure=True).status_code, 302)
        self.assertEqual(a.post(url, data("rename", "Stale"), secure=True).status_code, 409)
        row = a.get(url, secure=True).context["application"]
        self.assertEqual(row.revision, 2)
        self.assertEqual(row.payload["spec"]["title"], "Renamed")
        duplicate = a.post(url, data("duplicate", "Copy"), secure=True)
        self.assertEqual(duplicate.status_code, 302)
        new = a.get(duplicate["Location"], secure=True).context["application"]
        self.assertNotEqual(new.generation, row.generation)
        self.assertEqual(new.revision, 1)
        self.assertEqual(new.payload["spec"]["title"], "Copy")
        self.assertEqual(a.post(url, data("delete"), secure=True).status_code, 400)
        self.assertEqual(a.post(url, {**data("delete"), "confirm_delete": "yes"}, secure=True).status_code, 302)
        self.assertEqual(a.get(url, secure=True).status_code, 404)
        self.assertEqual(a.get(duplicate["Location"], secure=True).status_code, 200)
