"""Private synthetic TLS qualification entry point."""

import os

os.environ["DJANGO_SETTINGS_MODULE"] = "gateway.pilot_settings"
from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
