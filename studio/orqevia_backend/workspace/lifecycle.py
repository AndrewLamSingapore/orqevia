"""Synthetic workspace lifecycle; all row access uses the authenticated owner."""

import copy
import hashlib
import io
import json
import zipfile
from pathlib import Path
from django.conf import settings
import re
import uuid
from django import forms
from django.db import transaction
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .models import Application
from .preview import enabled, scope, screen, CreateForm, LABELS
from .validation import validate

MAX_REVISION = 9007199254740991


class LifecycleForm(forms.Form):
    action = forms.ChoiceField(
        choices=[("rename", "Rename"), ("duplicate", "Duplicate"), ("delete", "Delete")], widget=forms.HiddenInput
    )
    generation = forms.UUIDField(widget=forms.HiddenInput)
    revision = forms.IntegerField(min_value=1, max_value=MAX_REVISION, widget=forms.HiddenInput)
    title = forms.CharField(max_length=80, required=False)

    def clean(self):
        data = super().clean()
        if data.get("action") in ("rename", "duplicate"):
            title = CreateForm({"title": data.get("title", ""), "template": "tasks"})
            if not title.is_valid():
                self.add_error("title", "Enter a valid application title.")
            else:
                data["title"] = title.cleaned_data["title"]
        return data


def owned(request, application_id, lock=False):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", application_id):
        raise Http404
    scope(request.user)
    rows = Application.objects.filter(owner_id=request.user.pk, application_id=application_id)
    if lock:
        rows = rows.select_for_update()
    row = rows.first()
    if row is None:
        raise Http404
    return row


def detail_screen(request, row, status=200, message=None):
    initial = {"generation": str(row.generation), "revision": row.revision, "title": row.payload["spec"]["title"]}
    forms_by_action = {
        action: LifecycleForm(initial={**initial, "action": action}, prefix=action)
        for action in ("rename", "duplicate", "delete")
    }
    response = screen(
        request,
        "application",
        application=row,
        title=row.payload["spec"]["title"],
        template_name=LABELS[row.payload["spec"]["template"]],
        record_count=len(row.payload["records"]),
        message=message,
        rename_form=forms_by_action["rename"],
        duplicate_form=forms_by_action["duplicate"],
        delete_form=forms_by_action["delete"],
    )
    response.status_code = status
    return response


@never_cache
@require_http_methods(["GET", "POST"])
def detail(request, application_id):
    enabled()
    if not request.user.is_authenticated:
        return redirect("oq-preview-login")
    with transaction.atomic():
        row = owned(request, application_id, lock=request.method == "POST")
        if request.method == "GET":
            return detail_screen(request, row)
        action = request.POST.get("operation")
        if action not in ("rename", "duplicate", "delete"):
            return detail_screen(request, row, 400, "Invalid action.")
        form = LifecycleForm(request.POST, prefix=action)
        if not form.is_valid() or form.cleaned_data["action"] != action:
            return detail_screen(request, row, 400, "Invalid application action. Check the title and try again.")
        data = form.cleaned_data
        if row.generation != data["generation"] or row.revision != data["revision"]:
            return detail_screen(
                request, row, 409, "This application changed. Review the current revision and try again."
            )
        if action == "delete":
            if request.POST.get("confirm_delete") != "yes":
                return detail_screen(request, row, 400, "Confirm deletion before continuing.")
            row.delete()
            return redirect("oq-preview-home")
        payload = copy.deepcopy(row.payload)
        payload["spec"]["title"] = data["title"]
        payload = validate(payload)
        if action == "duplicate":
            duplicate = Application.objects.create(
                owner_id=request.user.pk, application_id=uuid.uuid4().hex, payload=payload
            )
            return redirect("oq-preview-detail", application_id=duplicate.application_id)
        if row.revision >= MAX_REVISION:
            return detail_screen(request, row, 409, "Revision limit reached. Duplicate the application to continue.")
        row.payload = payload
        row.revision += 1
        row.save(update_fields=["payload", "revision"])
        return redirect("oq-preview-detail", application_id=row.application_id)


@never_cache
@require_http_methods(["GET"])
def export(request, application_id):
    enabled()
    if not request.user.is_authenticated:
        return redirect("oq-preview-login")
    with transaction.atomic():
        row = owned(request, application_id)
        response = JsonResponse(
            {"schema": "orqevia.application.v1", **validate(row.payload)}, json_dumps_params={"ensure_ascii": False}
        )
        response["Content-Disposition"] = 'attachment; filename="orqevia-application.json"'
        response["X-Content-Type-Options"] = "nosniff"
        return response


# Exact canonical candidate from ORQEVIA PR #547; packaged at build/test
# time, never fetched from a request or from an owner-only runtime endpoint.
SCAFFOLD_REVISION = "99868d6718ba6ba0f97f24c42e20c400bf7818c6"
SCAFFOLD_BLOB = "37d444093af85ab273d141145c625e04d0c784d4"
INVENTORY_FILES = {"inventory.py", "config/app.json", "README.md"}
SCAFFOLD_FILES = {
    "README.md",
    "config/app.json",
    "backend/app.py",
    "frontend/index.html",
    "frontend/app.js",
    "tests/test_app.py",
    "deploy/Dockerfile",
    "deploy/healthcheck.sh",
    ".env.example",
    "docs/ARCHITECTURE.md",
}


def scaffold_module():
    if not getattr(settings, "ORQEVIA_SCAFFOLD_PREVIEW", False):
        return None
    path = Path(__file__).with_name("_canonical_scaffolding.py")
    try:
        source = path.read_bytes()
    except OSError:
        return None
    blob = hashlib.sha1(b"blob " + str(len(source)).encode("ascii") + b"\0" + source, usedforsecurity=False).hexdigest()
    if blob != SCAFFOLD_BLOB:
        return None
    from . import _canonical_scaffolding

    return _canonical_scaffolding


@never_cache
@require_http_methods(["POST"])
def scaffold_download(request, application_id):
    enabled()
    if not request.user.is_authenticated:
        return redirect("oq-preview-login")
    with transaction.atomic():
        row = owned(request, application_id)
        # Only the validated specification is passed, never record data,
        # credentials, customer identifiers or caller-supplied tool arguments.
        spec = validate(row.payload)["spec"]
    generator = scaffold_module()
    if generator is None:
        return JsonResponse({"ok": False, "code": "SCAFFOLD_UNAVAILABLE"}, status=503)
    try:
        if spec["template"] == "inventory":
            result = generator.generate_inventory_project(spec)
            expected = INVENTORY_FILES
            classification = "OFFLINE_INVENTORY_CANDIDATE_NOT_DEPLOYED_OR_EXECUTED"
        else:
            result = generator.generate_project(
                {
                    "name": spec["title"],
                    "description": "Generic reviewable ORQEVIA source skeleton. Not a conversion of the stored CRUD application.",
                    "include_db": False,
                }
            )
            expected = SCAFFOLD_FILES
            classification = "GENERIC_SOURCE_SKELETON_NOT_DEPLOYED_OR_EXECUTED"
    except (ValueError, UnicodeError):
        return JsonResponse({"ok": False, "code": "SCAFFOLD_REJECTED"}, status=400)
    files = dict(result.files)
    if set(files) != expected or sum(len(v.encode("utf-8")) for v in files.values()) > 256 * 1024:
        return JsonResponse({"ok": False, "code": "SCAFFOLD_OUTPUT_REJECTED"}, status=503)
    manifest = {
        "schema": "orqevia.source-candidate.v1",
        "canonical_revision": SCAFFOLD_REVISION,
        "canonical_blob": SCAFFOLD_BLOB,
        "classification": classification,
        "execution_performed": False,
        "application_records_included": False,
        "artifact": json.loads(result.to_json()),
    }
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            archive.writestr(name, content.encode("utf-8"))
        archive.writestr("ORQEVIA-SOURCE-CANDIDATE.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    response = HttpResponse(output.getvalue(), content_type="application/zip")
    response["Content-Disposition"] = 'attachment; filename="orqevia-source-candidate.zip"'
    response["X-Content-Type-Options"] = "nosniff"
    return response
