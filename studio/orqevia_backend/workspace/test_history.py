import copy
import json
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import TestCase, Client, override_settings
from django.urls import reverse
from .models import ApplicationVersion
from .tests import PAYLOAD


@override_settings(ORQEVIA_WORKSPACE_PREVIEW=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class HistoryAcceptanceTests(TestCase):
    def test_api_archive_studio_restore_and_retention(self):
        a, b = Client(), Client()
        owner = get_user_model().objects.create_user(username="history-a")
        other = get_user_model().objects.create_user(username="history-b")
        a.force_login(owner)
        b.force_login(other)
        api = "/api/applications/history/"

        def write(method, data):
            return a.generic(method, api, data=json.dumps(data), content_type="application/json", secure=True)

        payload = copy.deepcopy(PAYLOAD)
        result = write("POST", {"application": payload}).json()
        generation = result["generation"]
        url = reverse("oq-preview-history", args=["history"])
        self.assertContains(a.get(url, secure=True), "No previous revisions")
        for revision in range(1, 23):
            payload["spec"]["title"] = "Revision " + str(revision + 1)
            self.assertEqual(
                write(
                    "PUT", {"application": payload, "expectedGeneration": generation, "expectedRevision": revision}
                ).status_code,
                200,
            )
        self.assertEqual(b.get(url, secure=True).status_code, 404)
        page = a.get(url, secure=True)
        self.assertEqual([item["revision"] for item in page.context["items"]], list(range(22, 2, -1)))
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('orqevia.owner_id', %s, true)", [str(other.pk)])
            self.assertEqual(ApplicationVersion.objects.count(), 0)
        data = {"generation": generation, "revision": 23, "target": 3, "confirm": "on"}
        self.assertEqual(b.post(url, data, secure=True).status_code, 404)
        self.assertEqual(a.post(url, {**data, "revision": 22}, secure=True).status_code, 409)
        self.assertEqual(a.post(url, {**data, "target": 1}, secure=True).status_code, 404)
        self.assertEqual(a.post(url, data, secure=True).status_code, 302)
        current = a.get(api, secure=True).json()
        self.assertEqual(current["revision"], 24)
        self.assertEqual(current["application"]["spec"]["title"], "Revision 3")
        self.assertEqual(a.post(url, data, secure=True).status_code, 409)
        self.assertEqual(write("DELETE", {"expectedGeneration": generation, "expectedRevision": 24}).status_code, 200)
        self.assertEqual(a.get(url, secure=True).status_code, 404)
        self.assertEqual(write("POST", {"application": PAYLOAD}).status_code, 201)
        self.assertContains(a.get(url, secure=True), "No previous revisions")
