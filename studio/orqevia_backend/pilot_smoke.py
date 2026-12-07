"""Exercise actual separate-role staging using disposable synthetic identities."""

import json
import os
import sys

import django

django.setup()
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.test import Client
from workspace.models import Application, ApplicationVersion
from workspace.tests import PAYLOAD

PASSWORD = "Synthetic-Pilot-Only-Qz39!"
URL = "/api/applications/pilot-check/"


def seed():
    assert os.environ["POSTGRES_USER"] == "oq_ci"
    for name in ("pilot-a", "pilot-b"):
        get_user_model().objects.create_user(username=name, password=PASSWORD)


def check():
    assert os.environ["POSTGRES_USER"] == "oq_runtime"
    with connection.cursor() as c:
        c.execute("""SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole,
            has_schema_privilege(current_user,'public','CREATE'),
            has_table_privilege(current_user,'auth_user','INSERT'),
            has_table_privilege(current_user,'django_migrations','UPDATE')
            FROM pg_roles WHERE rolname=current_user""")
        assert c.fetchone() == (False,) * 7
        c.execute("""SELECT count(*) FROM pg_class t JOIN pg_namespace n
            ON t.relnamespace=n.oid WHERE n.nspname='public'
            AND t.relowner=(SELECT oid FROM pg_roles WHERE rolname=current_user)""")
        assert c.fetchone() == (0,)
        c.execute("""SELECT count(*) FROM pg_auth_members
            WHERE member=(SELECT oid FROM pg_roles WHERE rolname=current_user)""")
        assert c.fetchone() == (0,)

    def login(name):
        client = Client(enforce_csrf_checks=True, HTTP_HOST="localhost")
        assert client.get("/preview/sign-in/", secure=True).status_code == 200
        response = client.post(
            "/preview/sign-in/",
            {"username": name, "password": PASSWORD},
            secure=True,
            HTTP_ORIGIN="https://localhost",
            HTTP_X_CSRFTOKEN=client.cookies["oq_studio_pilot_csrf"].value,
        )
        assert response.status_code == 302, response.status_code
        assert client.get("/preview/", secure=True).status_code == 200
        return client

    a, b = login("pilot-a"), login("pilot-b")

    def call(client, method, payload=None):
        return client.generic(
            method,
            URL,
            json.dumps(payload or {}),
            content_type="application/json",
            secure=True,
            HTTP_ORIGIN="https://localhost",
            HTTP_X_CSRFTOKEN=client.cookies["oq_studio_pilot_csrf"].value,
        )

    for url in ("/preview/register/", "/preview/recover/", "/preview/verify/a/b/", "/preview/reset/a/b/"):
        assert a.get(url, secure=True).status_code == 404, url
    created = call(a, "POST", {"application": PAYLOAD})
    assert created.status_code == 201, created.status_code
    assert call(b, "GET").status_code == 404
    token = {"expectedRevision": 1, "expectedGeneration": created.json()["generation"]}
    assert call(b, "PUT", {**token, "application": PAYLOAD}).status_code == 409
    assert call(a, "PUT", {**token, "application": PAYLOAD}).status_code == 200
    with transaction.atomic():
        with connection.cursor() as c:
            c.execute("SELECT set_config('orqevia.owner_id', '', true)")
        assert Application.objects.count() == 0
        assert ApplicationVersion.objects.count() == 0
    assert call(a, "DELETE", {**token, "expectedRevision": 2}).status_code == 200
    print("Separate runtime role, owner isolation, history write, CSRF and operator-only identity: PASS")


if __name__ == "__main__":
    {"seed": seed, "check": check}[sys.argv[1]]()
