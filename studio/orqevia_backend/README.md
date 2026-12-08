# Independent ORQEVIA Python gateway — staging candidate

No external database, ABEX access, paid subscription or production credentials are required for CI. The frontend remains unchanged. The candidate uses Django 5.2 LTS and PostgreSQL, server-side sessions, CSRF, and an owner-scoped bounded declarative application contract matching the existing three Creation Engine templates. Application generation and revision are both required for atomic replacement/deletion. PostgreSQL FORCE RLS provides a separate ownership predicate against accidental unscoped queries under a non-superuser role. The owner context is transaction-local and derived only from Django's authenticated session; this is not protection against arbitrary SQL execution or a compromised application process.

CI provisions a disposable PostgreSQL 17 service and a non-superuser, non-BYPASSRLS test database role. Tests include cross-account access, stale generations, validation, session and CSRF. No customer signup route is exposed, and no actual customer is enrolled.

Compose is a loopback-only qualification scaffold, not production-ready. Supply unique local secrets through environment variables (never commit them), start db, and provision oq_local as a non-superuser, non-BYPASSRLS database owner using a trusted administrative session, then migrate with docker compose run --rm gateway python manage.py migrate. Use a trusted local HTTPS reverse proxy or Django secure test client; secure redirect/cookies are intentionally enabled. Do not use Django runserver in production.

Release blockers: production-grade WSGI server and pinned image digests, separate least-privilege migration and runtime roles, database-level quota and immutable generation constraints, request limits and rate limiting, verification email and reset flows, secure signup, session revocation policy, retention and deletion workflows (including owner deletion under RLS), encrypted backup/restore and portability drill, version archive parity and frontend integration, independent staging HTTPS and browser testing. Production must not connect to either existing Supabase project. No public deployment until all gates pass. The account-storage JavaScript candidate remains disabled and separate.


## Canonical offline construction and intelligence source catalog

The Studio candidate may package the exact reviewed ORQEVIA revision without a
runtime connection to ABEX or DELL. From this directory, with the canonical
repository and its pinned revision already available locally:

```sh
python package_canonical.py /path/to/local/orqevia
docker compose build gateway
```

The packager reads exact Git objects, verifies their blob IDs, derives source
counts without executing intelligence modules, and installs only the canonical
scaffolding module and the bounded source catalog. It does not copy owner
configuration, agent credentials, databases, model weights, or live services.
Generated package outputs are ignored by Git; regenerate them for each build.
The existing Docker build includes these files if prepared before building.
This command is a build procedure, not a verified physical-host or production
deployment. The existing synthetic-only preview and scaffold settings still
need explicit local test configuration; normal defaults remain disabled.

The source catalog reports registered identities, responsibility counts, Fabric
contracts and Academy rooms, not their current operational status. Library and
God's Eye remain governed owner services; no customer runtime dispatch or
telemetry bridge has been enabled. Deterministic Studio operation does not depend
on live intelligence.

For the next independent customer candidate, retain the already implemented
Django/PostgreSQL workspace path. Supabase remains a separate qualified synthetic
alternative, not a second required identity provider. Production selection still
requires comparable recovery, tenant isolation, backup/restore, operational cost,
hosting and portability evidence. No database migration is implied.
