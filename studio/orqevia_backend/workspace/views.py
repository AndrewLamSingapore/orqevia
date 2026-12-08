import json
import re
import uuid
from django.contrib.auth import authenticate, login, logout
from django.core.exceptions import RequestDataTooBig
from django.db import connection, transaction, IntegrityError
from django.db.models import F
from django.http import JsonResponse
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_http_methods
from .models import Application
from .validation import validate

MAX_REV = 9007199254740991


def error(code, status):
    return JsonResponse({"ok": False, "code": code}, status=status)


def body(request):
    if request.content_type != "application/json":
        raise ValueError("invalid content type")
    value = json.loads(request.body)
    if not isinstance(value, dict):
        raise ValueError("invalid body")
    return value


@ensure_csrf_cookie
@require_http_methods(["GET"])
def session(request):
    return JsonResponse({"authenticated": request.user.is_authenticated})


@require_http_methods(["POST"])
def sign_in(request):
    try:
        data = body(request)
        username, password = data.get("username"), data.get("password")
        if (
            not isinstance(username, str)
            or not isinstance(password, str)
            or len(username) > 150
            or len(password) > 1024
        ):
            raise ValueError("invalid credentials")
    except (ValueError, RequestDataTooBig):
        return error("INVALID_REQUEST", 400)
    user = authenticate(request, username=username, password=password)
    if user is None:
        return error("INVALID_CREDENTIALS", 401)
    login(request, user)
    return JsonResponse({"ok": True})


@require_http_methods(["POST"])
def sign_out(request):
    logout(request)
    return JsonResponse({"ok": True})


def serialize(row):
    return {
        "ok": True,
        "applicationId": row.application_id,
        "generation": str(row.generation),
        "revision": row.revision,
        "application": row.payload,
    }


@require_http_methods(["GET", "POST", "PUT", "DELETE"])
def application(request, application_id):
    if not request.user.is_authenticated:
        return error("AUTH_REQUIRED", 401)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", application_id):
        return error("INVALID_APPLICATION_ID", 400)
    try:
        data = body(request) if request.method != "GET" else {}
        payload = validate(data.get("application")) if request.method in ("POST", "PUT") else None
        if request.method in ("PUT", "DELETE"):
            revision = data.get("expectedRevision")
            if (
                type(revision) is not int
                or not 1 <= revision <= MAX_REV
                or (request.method == "PUT" and revision == MAX_REV)
            ):
                raise ValueError("invalid revision")
            generation = uuid.UUID(data["expectedGeneration"])
            if generation.version != 4:
                raise ValueError("invalid generation")
    except (ValueError, TypeError, KeyError, AttributeError, RequestDataTooBig, RecursionError):
        return error("INVALID_REQUEST", 400)
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('orqevia.owner_id', %s, true)", [str(request.user.pk)])
            rows = Application.objects.filter(owner_id=request.user.pk, application_id=application_id)
            if request.method == "GET":
                row = rows.first()
                return JsonResponse(serialize(row)) if row else error("NOT_FOUND", 404)
            if request.method == "POST":
                row = Application.objects.create(
                    owner_id=request.user.pk, application_id=application_id, payload=payload
                )
                return JsonResponse(serialize(row), status=201)
            matching = rows.filter(generation=generation, revision=revision)
            if request.method == "PUT":
                if matching.update(payload=payload, revision=F("revision") + 1) != 1:
                    return error("WRITE_NOT_ACCEPTED", 409)
                return JsonResponse(serialize(rows.get()))
            row = matching.select_for_update().first()
            if row is None:
                return error("WRITE_NOT_ACCEPTED", 409)
            row.delete()
            return JsonResponse({"ok": True, "deleted": True})
    except IntegrityError:
        return error("WRITE_NOT_ACCEPTED", 409)
