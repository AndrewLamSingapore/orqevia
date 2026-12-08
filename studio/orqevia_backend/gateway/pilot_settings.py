"""Explicit, synthetic-only operator-provisioned TLS staging profile.

Never use this profile for real customer data or public access.
"""

import os

if os.environ.get("ORQEVIA_PRIVATE_PILOT") != "1":
    raise RuntimeError("Explicit private pilot opt-in required")
if os.environ.get("POSTGRES_DB") != "orqevia" or os.environ.get("POSTGRES_USER") != "oq_runtime":
    raise RuntimeError("Private pilot requires its dedicated runtime database role")

from .settings import *  # noqa: F403,E402

ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
ROOT_URLCONF = "gateway.pilot_urls"
ORQEVIA_WORKSPACE_PREVIEW = True
ORQEVIA_SCAFFOLD_PREVIEW = True
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
SESSION_COOKIE_NAME = "oq_studio_pilot_session"
CSRF_COOKIE_NAME = "oq_studio_pilot_csrf"
SESSION_COOKIE_AGE = 1800
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SECURE_REFERRER_POLICY = "no-referrer"
SECURE_HSTS_SECONDS = 0  # Synthetic localhost certificate, not a public origin.
