"""Synthetic backup and restore checks; never run against customer databases."""

import copy
import json
import os
import sys
from pathlib import Path

import django

django.setup()
from django.contrib.sessions.models import Session
from django.db import connection, transaction
from django.test import Client
from pilot_smoke import PASSWORD
from workspace.models import Application, ApplicationVersion

URL = "/api/applications/pilot-recovery-inventory/"
FIXTURE = Path("/tests/fixtures/orqevia-portable-inventory-v1.json")


def require_runtime():
    assert os.environ["ORQEVIA_PRIVATE_PILOT"] == "1"
    assert os.environ["POSTGRES_USER"] == "oq_runtime"
    assert os.environ["POSTGRES_DB"] == "orqevia"
    assert os.environ["POSTGRES_HOST"] in {"oq-studio-db", "oq-studio-recovery-db"}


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
    assert response.status_code == 302
    return client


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


def payload(quantity):
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    result = copy.deepcopy({name: fixture[name] for name in ("spec", "records")})
    result["records"][0]["quantity"] = quantity
    return result


def seed():
    require_runtime()
    assert os.environ["POSTGRES_HOST"] == "oq-studio-db"
    for name, initial, revised in (("pilot-a", 12, 5), ("pilot-b", 99, 98)):
        client = login(name)
        created = call(client, "POST", {"application": payload(initial)})
        assert created.status_code == 201
        result = call(
            client,
            "PUT",
            {
                "application": payload(revised),
                "expectedRevision": 1,
                "expectedGeneration": created.json()["generation"],
            },
        )
        assert result.status_code == 200
        assert result.json()["revision"] == 2
    assert Session.objects.count() > 0
    print("Synthetic inventory records, two owners and archived revisions seeded")


def verify():
    require_runtime()
    assert os.environ["POSTGRES_HOST"] == "oq-studio-recovery-db"
    # Session rows are deliberately excluded from the logical backup.
    assert Session.objects.count() == 0
    assert Client(HTTP_HOST="localhost").get(URL, secure=True).status_code == 401
    a, b = login("pilot-a"), login("pilot-b")
    for client, expected in ((a, 5), (b, 98)):
        row = call(client, "GET")
        assert row.status_code == 200
        assert row.json()["revision"] == 2
        assert row.json()["application"] == payload(expected)

    a_row = call(a, "GET").json()
    b_row = call(b, "GET").json()
    assert a_row["generation"] != b_row["generation"]
    wrong = {
        "application": payload(0),
        "expectedRevision": 2,
        "expectedGeneration": a_row["generation"],
    }
    assert call(b, "PUT", wrong).status_code == 409
    assert call(a, "GET").json() == a_row
    assert call(b, "GET").json() == b_row

    # Confirm the restored policies deny unscoped access to current and archived rows.
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SELECT set_config('orqevia.owner_id', '', true)")
        assert Application.objects.count() == 0
        assert ApplicationVersion.objects.count() == 0

    # Exercise the restored archive trigger through a new valid update.
    updated = call(a, "PUT", {**wrong, "application": payload(7)})
    assert updated.status_code == 200
    assert updated.json()["revision"] == 3
    assert call(b, "GET").json() == b_row
    print("Restored inventory, tenant isolation, session exclusion and archive trigger: PASS")


if __name__ == "__main__":
    {"seed": seed, "verify": verify}[sys.argv[1]]()
