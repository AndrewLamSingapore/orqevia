"""Synthetic revision history and validated restoration."""

from django import forms
from django.db import transaction
from django.http import Http404
from django.shortcuts import redirect
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .models import ApplicationVersion
from .lifecycle import owned, MAX_REVISION
from .preview import enabled, screen
from .validation import validate


class RestoreForm(forms.Form):
    generation = forms.UUIDField(widget=forms.HiddenInput)
    revision = forms.IntegerField(min_value=1, max_value=MAX_REVISION, widget=forms.HiddenInput)
    target = forms.IntegerField(min_value=1, max_value=MAX_REVISION, widget=forms.HiddenInput)
    confirm = forms.BooleanField(label="Confirm restoration as a new revision")


@never_cache
@require_http_methods(["GET", "POST"])
def history(request, application_id):
    enabled()
    if not request.user.is_authenticated:
        return redirect("oq-preview-login")
    with transaction.atomic():
        row = owned(request, application_id, lock=True)
        versions = ApplicationVersion.objects.filter(application=row, generation=row.generation)
        status = 200
        message = None
        if request.method == "POST":
            form = RestoreForm(request.POST)
            if not form.is_valid():
                status, message = 400, "Confirm the requested restoration."
            elif (
                form.cleaned_data["generation"] != row.generation
                or form.cleaned_data["revision"] != row.revision
                or row.revision >= MAX_REVISION
            ):
                status, message = 409, "The application changed or reached its revision limit. Reload and try again."
            else:
                version = versions.filter(revision=form.cleaned_data["target"]).first()
                if version is None:
                    raise Http404
                try:
                    payload = validate(version.payload)
                except (ValueError, TypeError, UnicodeError, RecursionError):
                    status, message = 400, "The archived application could not be validated."
                else:
                    row.payload = payload
                    row.revision += 1
                    row.save(update_fields=["payload", "revision"])
                    return redirect("oq-preview-detail", application_id=row.application_id)
        items = [
            {
                "revision": v.revision,
                "archived_at": v.archived_at,
                "title": v.payload["spec"]["title"],
                "form": RestoreForm(
                    initial={"generation": row.generation, "revision": row.revision, "target": v.revision},
                    auto_id="history_" + str(v.revision) + "_%s",
                ),
            }
            for v in versions.order_by("-revision")[:20]
        ]
        response = screen(request, "history", application=row, items=items, message=message)
        response.status_code = status
        return response
