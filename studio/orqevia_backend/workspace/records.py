"""Owner-scoped record editing for the synthetic Studio preview."""

import copy
import uuid
from django import forms
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .lifecycle import owned, MAX_REVISION
from .preview import enabled, screen
from .validation import validate, string


class RecordForm(forms.Form):
    generation = forms.UUIDField(widget=forms.HiddenInput)
    revision = forms.IntegerField(min_value=1, max_value=MAX_REVISION, widget=forms.HiddenInput)

    def __init__(self, spec, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.spec = spec
        for field in spec["fields"]:
            kind = field["type"]
            options = {"label": field["label"]}
            if kind == "integer":
                control = forms.IntegerField(min_value=0, max_value=1000000000, **options)
            elif kind == "boolean":
                control = forms.BooleanField(required=False, **options)
            else:
                control = forms.CharField(max_length=200, **options)
            self.fields[field["id"]] = control

    def clean(self):
        data = super().clean()
        for field in self.spec["fields"]:
            key = field["id"]
            if field["type"] == "text" and key in data:
                try:
                    data[key] = string(data[key], 200)
                except (ValueError, UnicodeError):
                    self.add_error(key, "Enter valid text of at most 200 UTF-16 units.")
        return data


@never_cache
@require_http_methods(["GET", "POST"])
def edit(request, application_id, record_id=None):
    enabled()
    if not request.user.is_authenticated:
        return redirect("oq-preview-login")
    with transaction.atomic():
        row = owned(request, application_id, lock=request.method == "POST")
        spec = row.payload["spec"]
        records = row.payload["records"]
        existing = next((r for r in records if r["id"] == record_id), None)
        if record_id is not None and existing is None:
            raise Http404
        initial = {**(existing or {}), "generation": row.generation, "revision": row.revision}
        form = RecordForm(spec, request.POST if request.method == "POST" else None, initial=initial)
        status = 200
        message = None
        if request.method == "POST":
            if not form.is_valid():
                status = 400
            elif form.cleaned_data["generation"] != row.generation or form.cleaned_data["revision"] != row.revision:
                status = 409
                message = "This application changed. Return to the application and reload before editing."
            elif row.revision >= MAX_REVISION:
                status = 409
                message = "Revision limit reached."
            elif request.POST.get("operation") == "delete" and existing is not None:
                if request.POST.get("confirm_delete") != "yes":
                    status = 400
                    message = "Confirm deletion."
                else:
                    payload = copy.deepcopy(row.payload)
                    payload["records"] = [r for r in records if r["id"] != record_id]
            elif request.POST.get("operation") == "save":
                if existing is None and len(records) >= 100:
                    status = 409
                    message = "The 100-record preview limit has been reached."
                else:
                    updated = {"id": record_id or uuid.uuid4().hex}
                    updated.update({f["id"]: form.cleaned_data[f["id"]] for f in spec["fields"]})
                    payload = copy.deepcopy(row.payload)
                    payload["records"] = (
                        [updated if r["id"] == record_id else r for r in records]
                        if existing is not None
                        else [*records, updated]
                    )
            else:
                status = 400
                message = "Invalid record operation."
            if status == 200:
                row.payload = validate(payload)
                row.revision += 1
                row.save(update_fields=["payload", "revision"])
                return redirect("oq-preview-detail", application_id=application_id)
        response = screen(request, "record", application=row, form=form, editing=existing is not None, message=message)
        response.status_code = status
        return response
