"""Independent, synthetic-only workspace browser candidate."""

import uuid
import json
from pathlib import Path
from django import forms
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.exceptions import ValidationError
from django.core.mail import send_mail
from django.db import connection, transaction, IntegrityError
from django.http import Http404
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_encode, urlsafe_base64_decode
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .models import Application
from .validation import TEMPLATES, validate, string, import_application, MAX_APPLICATION_FILE_BYTES


class ActivationToken(PasswordResetTokenGenerator):
    def _make_hash_value(self, user, timestamp):
        return super()._make_hash_value(user, timestamp) + str(user.is_active)


activation = ActivationToken()
LABELS = {"inventory": "Inventory Manager", "tasks": "Task Tracker", "contacts": "Contact Directory"}


class RegisterForm(forms.Form):
    email = forms.EmailField(max_length=150, widget=forms.EmailInput(attrs={"autocomplete": "email"}))
    password = forms.CharField(
        max_length=1024, strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"})
    )

    def clean_email(self):
        return self.cleaned_data["email"].strip().lower()

    def clean(self):
        data = super().clean()
        if "email" in data and "password" in data:
            candidate = get_user_model()(username=data["email"], email=data["email"])
            try:
                validate_password(data["password"], candidate)
            except ValidationError as exc:
                self.add_error("password", exc)
        return data


class LoginForm(forms.Form):
    username = forms.CharField(max_length=150, widget=forms.TextInput(attrs={"autocomplete": "username"}))
    password = forms.CharField(
        max_length=1024, strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"})
    )


class CreateForm(forms.Form):
    title = forms.CharField(max_length=80)
    template = forms.ChoiceField(choices=list(LABELS.items()))

    def clean_title(self):
        try:
            return string(self.cleaned_data["title"], 80)
        except (ValueError, UnicodeError):
            raise forms.ValidationError("Use a shorter application title.")


def enabled():
    # Deliberately impossible to enable through a public request or environment variable.
    # Only isolated tests or explicit local settings may opt in; no real email delivery.
    if (
        not getattr(settings, "ORQEVIA_WORKSPACE_PREVIEW", False)
        or settings.EMAIL_BACKEND != "django.core.mail.backends.locmem.EmailBackend"
    ):
        raise Http404


def scope(user):
    with connection.cursor() as cursor:
        cursor.execute("SELECT set_config('orqevia.owner_id', %s, true)", [str(user.pk)])


def intelligence_catalog():
    """Only packaged source inventory; never query the owner or claim availability."""
    path = Path(__file__).with_name("_canonical_source_catalog.json")
    try:
        with path.open("rb") as stream:
            raw = stream.read(16385)
        if len(raw) > 16384:
            return None
        value = json.loads(raw)
        if not isinstance(value, dict) or value.get("schema") != "orqevia.studio.source-catalog.v1":
            return None
        if value.get("source_revision") != "99868d6718ba6ba0f97f24c42e20c400bf7818c6":
            return None
        if (
            value.get("classification") != "SOURCE_INVENTORY_ONLY"
            or value.get("live_service_status") != "UNVERIFIED"
            or value.get("execution_authority") is not False
        ):
            return None
        keys = ("agent_identities", "owned_responsibilities", "fabric_contracts", "academy_rooms")
        if any(type(value.get(key)) is not int or not 1 <= value[key] <= 1000 for key in keys):
            return None
        return {key: value[key] for key in keys}
    except (OSError, ValueError, UnicodeError, RecursionError):
        return None


def screen(request, mode, **context):
    response = render(request, "workspace/preview.html", {"mode": mode, **context})
    response["Referrer-Policy"] = "no-referrer"
    response["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    )
    return response


@never_cache
@require_http_methods(["GET", "POST"])
def home(request):
    enabled()
    if not request.user.is_authenticated:
        return redirect("oq-preview-login")
    importing = request.method == "POST" and request.POST.get("operation") == "import"
    form = CreateForm(request.POST if request.method == "POST" and not importing else None)
    import_error = None
    if importing:
        uploaded = request.FILES.get("application_file")
        try:
            if uploaded is None or uploaded.size > MAX_APPLICATION_FILE_BYTES:
                raise ValueError("invalid file size")
            payload = import_application(uploaded.read(MAX_APPLICATION_FILE_BYTES + 1))
        except (ValueError, TypeError, UnicodeError, RecursionError):
            import_error = "Choose a valid ORQEVIA application JSON file of at most 512 KiB."
        else:
            with transaction.atomic():
                scope(request.user)
                row = Application.objects.create(
                    owner_id=request.user.pk, application_id=uuid.uuid4().hex, payload=payload
                )
            return redirect("oq-preview-detail", application_id=row.application_id)
    if request.method == "POST" and not importing and form.is_valid():
        template = form.cleaned_data["template"]
        payload = validate(
            {
                "spec": {
                    "version": 1,
                    "template": template,
                    "title": form.cleaned_data["title"],
                    "record": {"inventory": "Item", "tasks": "Task", "contacts": "Contact"}[template],
                    "fields": [
                        {"id": key, "type": kind, "label": key.capitalize()} for key, kind in TEMPLATES[template]
                    ],
                },
                "records": [],
            }
        )
        with transaction.atomic():
            scope(request.user)
            Application.objects.create(owner_id=request.user.pk, application_id=uuid.uuid4().hex, payload=payload)
        return redirect("oq-preview-home")
    with transaction.atomic():
        scope(request.user)
        rows = list(Application.objects.filter(owner_id=request.user.pk).order_by("-id")[:101])
    cards = [
        {
            "title": row.payload["spec"]["title"],
            "template": LABELS[row.payload["spec"]["template"]],
            "revision": row.revision,
            "id": row.application_id,
        }
        for row in rows[:100]
    ]
    response = screen(
        request,
        "workspace",
        form=form,
        cards=cards,
        truncated=len(rows) > 100,
        import_error=import_error,
        source_catalog=intelligence_catalog(),
    )
    if import_error:
        response.status_code = 400
    return response


@never_cache
@require_http_methods(["GET", "POST"])
def register(request):
    enabled()
    if request.user.is_authenticated:
        return redirect("oq-preview-home")
    form = RegisterForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"]
        User = get_user_model()
        try:
            with transaction.atomic():
                if not User.objects.filter(email__iexact=email).exists():
                    user = User.objects.create_user(
                        username=email, email=email, password=form.cleaned_data["password"], is_active=False
                    )
                    path = reverse(
                        "oq-preview-verify",
                        args=[urlsafe_base64_encode(force_bytes(user.pk)), activation.make_token(user)],
                    )
                    send_mail(
                        "ORQEVIA synthetic verification", path, "preview@example.invalid", [email], fail_silently=False
                    )
        except IntegrityError:
            pass
        return screen(
            request,
            "notice",
            message="If eligible, an activation message has been prepared in the synthetic mail outbox.",
        )
    return screen(request, "register", form=form)


@never_cache
@require_http_methods(["GET", "POST"])
def verify(request, uid, token):
    enabled()
    try:
        user_id = force_str(urlsafe_base64_decode(uid))
        with transaction.atomic():
            user = get_user_model().objects.select_for_update().get(pk=user_id, is_active=False)
            if not activation.check_token(user, token):
                raise ValueError
            if request.method == "POST":
                user.is_active = True
                user.save(update_fields=["is_active"])
                return screen(request, "notice", message="Account activated. You can now sign in.")
    except (ValueError, TypeError, OverflowError, ValidationError, get_user_model().DoesNotExist):
        return screen(request, "notice", message="This activation link is invalid or expired.")
    return screen(request, "verify")


@never_cache
@require_http_methods(["GET", "POST"])
def sign_in(request):
    enabled()
    if request.user.is_authenticated:
        return redirect("oq-preview-home")
    form = LoginForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        user = authenticate(
            request, username=form.cleaned_data["username"].strip().lower(), password=form.cleaned_data["password"]
        )
        if user is not None:
            login(request, user)
            return redirect("oq-preview-home")
        form.add_error(None, "Sign-in was not accepted.")
    return screen(request, "login", form=form)


@never_cache
@require_http_methods(["POST"])
def sign_out(request):
    enabled()
    logout(request)
    return redirect("oq-preview-login")


class RecoveryToken(PasswordResetTokenGenerator):
    key_salt = "orqevia.preview.synthetic.recovery.v1"

    def _make_hash_value(self, user, timestamp):
        return super()._make_hash_value(user, timestamp) + str(user.is_active)


recovery = RecoveryToken()


class RecoveryRequestForm(forms.Form):
    email = forms.EmailField(max_length=150, widget=forms.EmailInput(attrs={"autocomplete": "email"}))


class RecoveryPasswordForm(forms.Form):
    password = forms.CharField(
        max_length=1024, strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"})
    )
    confirm_password = forms.CharField(
        max_length=1024, strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "new-password"})
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)

    def clean(self):
        data = super().clean()
        if "password" in data and "confirm_password" in data:
            if data["password"] != data["confirm_password"]:
                self.add_error("confirm_password", "Passwords must match.")
            else:
                try:
                    validate_password(data["password"], self.user)
                except ValidationError as exc:
                    self.add_error("password", exc)
        return data


@never_cache
@require_http_methods(["GET", "POST"])
def request_recovery(request):
    enabled()
    form = RecoveryRequestForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        email = form.cleaned_data["email"].strip().lower()
        # Preview accounts use their normalized email as the unique username.
        user = get_user_model().objects.filter(username=email, email__iexact=email, is_active=True).first()
        if user is not None and user.has_usable_password():
            path = reverse(
                "oq-preview-reset", args=[urlsafe_base64_encode(force_bytes(user.pk)), recovery.make_token(user)]
            )
            send_mail("ORQEVIA synthetic recovery", path, "preview@example.invalid", [user.email], fail_silently=False)
        return screen(
            request, "notice", message="If eligible, a recovery message has been prepared in the synthetic mail outbox."
        )
    return screen(request, "recover", form=form)


@never_cache
@require_http_methods(["GET", "POST"])
def reset_password(request, uid, token):
    enabled()
    try:
        user_id = force_str(urlsafe_base64_decode(uid))
        with transaction.atomic():
            user = get_user_model().objects.select_for_update().get(pk=user_id, is_active=True)
            if not user.has_usable_password() or not recovery.check_token(user, token):
                raise ValueError
            form = RecoveryPasswordForm(user, request.POST if request.method == "POST" else None)
            if request.method == "POST" and form.is_valid():
                user.set_password(form.cleaned_data["password"])
                user.save(update_fields=["password"])
                # Django session auth hashes reject previous sessions on their next use.
                logout(request)
                return screen(request, "notice", message="Password updated. Sign in with your new password.")
    except (ValueError, TypeError, OverflowError, ValidationError, get_user_model().DoesNotExist):
        return screen(request, "notice", message="This recovery link is invalid or expired.")
    return screen(request, "reset", form=form)
