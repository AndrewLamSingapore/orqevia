from django.urls import path
from workspace import views, preview, lifecycle, records, history

urlpatterns = [
    path("api/session/", views.session),
    path("api/sign-in/", views.sign_in),
    path("api/sign-out/", views.sign_out),
    path("api/applications/<str:application_id>/", views.application),
]

urlpatterns += [
    path("preview/", preview.home, name="oq-preview-home"),
    path("preview/applications/<str:application_id>/", lifecycle.detail, name="oq-preview-detail"),
    path("preview/applications/<str:application_id>/export/", lifecycle.export, name="oq-preview-export"),
    path(
        "preview/applications/<str:application_id>/scaffold/", lifecycle.scaffold_download, name="oq-preview-scaffold"
    ),
    path("preview/applications/<str:application_id>/history/", history.history, name="oq-preview-history"),
    path("preview/applications/<str:application_id>/records/new/", records.edit, name="oq-preview-record-new"),
    path(
        "preview/applications/<str:application_id>/records/edit/<path:record_id>/",
        records.edit,
        name="oq-preview-record-edit",
    ),
    path("preview/register/", preview.register, name="oq-preview-register"),
    path("preview/sign-in/", preview.sign_in, name="oq-preview-login"),
    path("preview/sign-out/", preview.sign_out, name="oq-preview-logout"),
    path("preview/recover/", preview.request_recovery, name="oq-preview-recover"),
    path("preview/reset/<str:uid>/<str:token>/", preview.reset_password, name="oq-preview-reset"),
    path("preview/verify/<str:uid>/<str:token>/", preview.verify, name="oq-preview-verify"),
]
