"""Qualification of the local-only configuration; no live database is opened."""

import os
from pathlib import Path
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase


class LocalPreviewSettingsTests(SimpleTestCase):
    def check_settings(self, **changes):
        env = dict(
            os.environ,
            ORQEVIA_LOCAL_PREVIEW="1",
            POSTGRES_DB="orqevia_studio_preview",
            POSTGRES_USER="oq_preview",
            POSTGRES_HOST="127.0.0.1",
            POSTGRES_PASSWORD="synthetic-settings-only",
            ORQEVIA_SECRET_KEY="synthetic-settings-only-" + "x" * 50,
        )
        env.update(changes)
        return subprocess.run(
            [
                sys.executable,
                "-c",
                "from gateway import local_preview as s; "
                "assert s.ORQEVIA_WORKSPACE_PREVIEW and s.ORQEVIA_SCAFFOLD_PREVIEW; "
                "assert s.EMAIL_BACKEND.endswith('locmem.EmailBackend'); "
                "assert set(s.ALLOWED_HOSTS) == {'localhost', '127.0.0.1', '[::1]'}; "
                "assert not s.SECURE_SSL_REDIRECT and not s.SESSION_COOKIE_SECURE; "
                "assert s.SESSION_COOKIE_NAME == 'oq_studio_local_preview_session'",
            ],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_explicit_local_profile(self):
        result = self.check_settings()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(settings.ORQEVIA_WORKSPACE_PREVIEW)
        self.assertTrue(settings.SESSION_COOKIE_SECURE)
        self.assertTrue(settings.CSRF_COOKIE_SECURE)
        self.assertTrue(settings.SECURE_SSL_REDIRECT)

    def test_reject_unsafe_configuration(self):
        for changes in (
            {"ORQEVIA_LOCAL_PREVIEW": "0"},
            {"POSTGRES_DB": "orqevia"},
            {"POSTGRES_HOST": "db.example.invalid"},
            {"POSTGRES_USER": "postgres"},
        ):
            with self.subTest(changes=changes):
                result = self.check_settings(**changes)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(
                    "Local preview requires"
                    if "ORQEVIA_LOCAL_PREVIEW" not in changes
                    else "Local Studio preview requires",
                    result.stderr,
                )
