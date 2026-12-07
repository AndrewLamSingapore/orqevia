"""Reuse the workspace, but deny all self-service identity enrolment routes."""
from django.http import Http404
from django.urls import path

from .urls import urlpatterns as original


def unavailable(request, *args, **kwargs):
    raise Http404


BLOCKED = {"oq-preview-register", "oq-preview-recover",
           "oq-preview-reset", "oq-preview-verify"}
urlpatterns = [
    path(str(item.pattern), unavailable, name=item.name)
    if item.name in BLOCKED else item
    for item in original
]
