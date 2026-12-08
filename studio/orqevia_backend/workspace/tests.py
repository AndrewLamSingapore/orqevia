import json
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import TestCase, Client
from .models import Application

URL = "/api/applications/sample/"
PAYLOAD = {
    "spec": {
        "version": 1,
        "template": "tasks",
        "title": "Tasks",
        "record": "Task",
        "fields": [
            {"id": "name", "label": "Name", "type": "text"},
            {"id": "owner", "label": "Owner", "type": "text"},
            {"id": "done", "label": "Done", "type": "boolean"},
        ],
    },
    "records": [{"id": "one", "name": "Synthetic task", "owner": "Synthetic owner", "done": False}],
}


class GatewayTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = get_user_model().objects.create_user(username="synthetic-a", password="synthetic-A-strong-password")
        cls.b = get_user_model().objects.create_user(username="synthetic-b", password="synthetic-B-strong-password")

    def setUp(self):
        self.a_client = Client()
        self.b_client = Client()
        self.a_client.force_login(self.a)
        self.b_client.force_login(self.b)

    def call(self, client, method, data=None):
        return client.generic(
            method, URL, data=json.dumps(data) if data is not None else "", content_type="application/json", secure=True
        )

    def test_isolation_and_generation(self):
        self.assertEqual(self.call(Client(), "GET").status_code, 401)
        row = self.call(self.a_client, "POST", {"application": PAYLOAD, "ownerId": self.b.pk})
        self.assertEqual(row.status_code, 201)
        token = {"expectedRevision": 1, "expectedGeneration": row.json()["generation"]}
        self.assertEqual(self.call(self.b_client, "GET").status_code, 404)
        self.assertEqual(self.call(self.b_client, "PUT", {**token, "application": PAYLOAD}).status_code, 409)
        self.assertEqual(self.call(self.b_client, "DELETE", token).status_code, 409)
        updated = self.call(self.a_client, "PUT", {**token, "application": PAYLOAD})
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["revision"], 2)
        self.assertEqual(self.call(self.a_client, "PUT", {**token, "application": PAYLOAD}).status_code, 409)
        self.assertEqual(self.call(self.a_client, "DELETE", {**token, "expectedRevision": 2}).status_code, 200)
        second = self.call(self.a_client, "POST", {"application": PAYLOAD})
        self.assertNotEqual(second.json()["generation"], token["expectedGeneration"])
        self.assertEqual(self.call(self.a_client, "DELETE", token).status_code, 409)

    def test_db_rls(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")
            self.assertEqual(cursor.fetchone(), (False, False))
        self.assertEqual(self.call(self.a_client, "POST", {"application": PAYLOAD}).status_code, 201)
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('orqevia.owner_id', '', true)")
            self.assertEqual(Application.objects.count(), 0)
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('orqevia.owner_id', %s, true)", [str(self.b.pk)])
            self.assertEqual(Application.objects.count(), 0)
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('orqevia.owner_id', %s, true)", [str(self.a.pk)])
            self.assertEqual(Application.objects.count(), 1)

    def test_csrf_and_session(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post("/api/sign-in/", {}, secure=True).status_code, 403)
        self.assertEqual(client.get("/api/session/", secure=True).status_code, 200)
        token = client.cookies["csrftoken"].value
        response = client.post(
            "/api/sign-in/",
            json.dumps({"username": self.a.username, "password": "synthetic-A-strong-password"}),
            content_type="application/json",
            secure=True,
            HTTP_X_CSRFTOKEN=token,
            HTTP_ORIGIN="https://testserver",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(client.get("/api/session/", secure=True).json()["authenticated"])
        self.assertEqual(client.post("/api/sign-out/", secure=True).status_code, 403)
        token = client.cookies["csrftoken"].value
        self.assertEqual(
            client.post(
                "/api/sign-out/", secure=True, HTTP_X_CSRFTOKEN=token, HTTP_ORIGIN="https://testserver"
            ).status_code,
            200,
        )
        self.assertFalse(client.get("/api/session/", secure=True).json()["authenticated"])

    def test_validation(self):
        self.assertEqual(
            self.call(self.a_client, "POST", {"application": {"spec": {}, "records": []}}).status_code, 400
        )
        self.assertEqual(self.call(self.a_client, "POST", {"application": PAYLOAD}).status_code, 201)
        self.assertEqual(self.call(self.a_client, "POST", {"application": PAYLOAD}).status_code, 409)
        self.assertEqual(
            self.call(
                self.a_client,
                "PUT",
                {
                    "expectedRevision": 9007199254740991,
                    "expectedGeneration": "12345678-1234-4234-8234-123456789abc",
                    "application": PAYLOAD,
                },
            ).status_code,
            400,
        )
