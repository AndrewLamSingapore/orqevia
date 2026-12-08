from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, Client, override_settings

PREVIEW = "/preview/"
LOGIN = PREVIEW + "sign-in/"
REGISTER = PREVIEW + "register/"
PASSWORD = "Synthetic-Qz39-passphrase!"


class DisabledPreviewTests(TestCase):
    def test_preview_is_disabled(self):
        for url in (PREVIEW, LOGIN, REGISTER):
            self.assertEqual(self.client.get(url, secure=True).status_code, 404)


@override_settings(ORQEVIA_WORKSPACE_PREVIEW=True, EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
class PreviewAcceptanceTests(TestCase):
    def post(self, client, url, data):
        return client.post(
            url, data, secure=True, HTTP_ORIGIN="https://testserver", HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value
        )

    def test_activation_and_workspace_isolation(self):
        a = Client(enforce_csrf_checks=True)
        b = Client(enforce_csrf_checks=True)
        self.assertEqual(a.get(PREVIEW, secure=True).status_code, 302)
        self.assertEqual(a.post(REGISTER, {}, secure=True).status_code, 403)
        self.assertContains(a.get(REGISTER, secure=True), "Create your account")
        self.post(a, REGISTER, {"email": "synthetic-one@example.com", "password": PASSWORD})
        user = get_user_model().objects.get(username="synthetic-one@example.com")
        self.assertFalse(user.is_active)
        self.assertEqual(len(mail.outbox), 1)
        activation_path = mail.outbox[0].body
        self.assertContains(a.get(LOGIN, secure=True), "Welcome back")
        self.assertEqual(self.post(a, LOGIN, {"username": user.username, "password": PASSWORD}).status_code, 200)
        self.assertContains(a.get(activation_path, secure=True), "Confirm activation")
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertContains(self.post(a, activation_path, {}), "Account activated")
        user.refresh_from_db()
        self.assertTrue(user.is_active)
        self.assertContains(a.get(activation_path, secure=True), "invalid or expired")
        self.assertEqual(self.post(a, LOGIN, {"username": user.username, "password": PASSWORD}).status_code, 302)
        self.assertContains(a.get(PREVIEW, secure=True), "No applications yet")
        self.assertEqual(
            self.post(a, PREVIEW, {"title": "Synthetic inventory <script>", "template": "inventory"}).status_code, 302
        )
        page = a.get(PREVIEW, secure=True)
        self.assertContains(page, "Synthetic inventory &lt;script&gt;")
        self.assertNotContains(page, "Synthetic inventory <script>")
        other = get_user_model().objects.create_user(username="synthetic-two", password=PASSWORD)
        b.force_login(other)
        self.assertNotContains(b.get(PREVIEW, secure=True), "Synthetic inventory")
        self.assertContains(b.get(PREVIEW, secure=True), "No applications yet")
        self.assertEqual(a.get(PREVIEW + "sign-out/", secure=True).status_code, 405)
        self.assertEqual(self.post(a, PREVIEW + "sign-out/", {}).status_code, 302)
        self.assertEqual(a.get(PREVIEW, secure=True).status_code, 302)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    def test_non_synthetic_mail_disables_preview(self):
        self.assertEqual(self.client.get(REGISTER, secure=True).status_code, 404)
