"""Explicit, synthetic-only Studio browser settings for loopback development.

Use the normal gateway.settings in every non-local deployment. Never use this
module for real accounts, real customer data, remote access or public hosting.
"""

import os

if os.environ.get("ORQEVIA_LOCAL_PREVIEW") != "1":
    raise RuntimeError("Local Studio preview requires explicit ORQEVIA_LOCAL_PREVIEW=1")
if os.environ.get("POSTGRES_DB") != "orqevia_studio_preview":
    raise RuntimeError("Local preview requires the dedicated orqevia_studio_preview database")
if os.environ.get("POSTGRES_HOST") not in {"127.0.0.1", "localhost", "::1"}:
    raise RuntimeError("Local preview requires loopback PostgreSQL")
if os.environ.get("POSTGRES_USER") != "oq_preview":
    raise RuntimeError("Local preview requires the dedicated oq_preview database role")

from .settings import *  # noqa: F403,E402

# Deliberately separate from the production-compatible settings module.
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
ORQEVIA_WORKSPACE_PREVIEW = True
ORQEVIA_SCAFFOLD_PREVIEW = True
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
# Plain HTTP is only for synthetic local testing on the loopback listener.
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SESSION_COOKIE_NAME = "oq_studio_local_preview_session"
CSRF_COOKIE_NAME = "oq_studio_local_preview_csrf"
