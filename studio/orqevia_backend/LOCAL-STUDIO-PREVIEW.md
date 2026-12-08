# Local ORQEVIA Studio preview

The browser workspace can now be enabled explicitly for synthetic local testing without changing the normal deployment defaults. This is not a public customer launch.

## Prerequisites

Use a disposable PostgreSQL 17 instance listening only on loopback. Create a fresh database named `orqevia_studio_preview` and a dedicated login role `oq_preview` that owns only this disposable database, with NOSUPERUSER and NOBYPASSRLS. Never reuse a live database or account. Supply a unique database password and random Django secret (at least 50 characters) privately in the environment.

From `orqevia_backend/`, using the existing Python environment and the reviewed canonical source checkout:

```sh
python -m pip install -r requirements.txt
python package_canonical.py /path/to/reviewed/orqevia
```

Set environment variables (illustrative POSIX shell; PowerShell users can use `$env:NAME = 'value'`):

```sh
export ORQEVIA_LOCAL_PREVIEW=1
export POSTGRES_DB=orqevia_studio_preview
export POSTGRES_USER=oq_preview
export POSTGRES_HOST=127.0.0.1
# Set POSTGRES_PASSWORD and ORQEVIA_SECRET_KEY privately before proceeding.
python manage.py migrate --settings=gateway.local_preview
python manage.py shell --settings=gateway.local_preview

```

In the Django shell, create an ordinary active synthetic account, not an administrator:

```python
from django.contrib.auth import get_user_model
from getpass import getpass
get_user_model().objects.create_user(username="preview-user", password=getpass("Synthetic password: "))
exit()
```

Then launch:

```sh
python manage.py runserver 127.0.0.1:8000 --noreload --settings=gateway.local_preview
```

The development server must bind to loopback only; do not publish, tunnel, reverse-proxy or expose it on a LAN. Open http://127.0.0.1:8000/preview/ in the browser on that host. Use only synthetic identities. The in-memory mail backend does not deliver activation or recovery mail to real users; browser signup is not a usable real-customer onboarding flow.

The local profile deliberately uses HTTP and distinct non-secure local cookie names. Default settings continue to require secure cookies and HTTPS and keep the preview unavailable. Never select the local profile in a public deployment.

## Release gates

Fresh exact-head CI, browser smoke test on the intended host, verified production identity and email delivery, rate limiting, TLS, production server, separate database roles, backup/restore and customer data controls remain required. See ORQEVIA issue #548 for live intelligence qualification. No live services or real accounts are enabled by this change.
