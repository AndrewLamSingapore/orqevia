# Studio deployment acceptance — 8 December 2026

## Incident and disposition

The Vercel production import of `studio/orqevia_backend` at revision `8ba6cd210ff61efe678abf391f4841c6ab54a50f` stopped during Django settings discovery with `DJANGO_SETTINGS_FAILED` and `KeyError: 'ORQEVIA_SECRET_KEY'`. Project `orqevia_backend` was observed not live. This is expected fail-closed behavior for absent required environment configuration, not a reason to weaken the secret requirement. See [deployment record](https://vercel.com/andrew-lam-singapore/orqevia_backend/6TQefThYBRRu1GXwBAn3hwMXAGB7).

Retain the failed deployment for investigation. Do not retry public production, add dummy credentials, select a local preview profile on Vercel, connect an existing production/Supabase database, or use the owner runtime credentials. The public Authority Engine is a distinct application and must remain unaffected.

## Reuse existing qualification

Follow [private pilot](PRIVATE-PILOT.md), [local preview](orqevia_backend/LOCAL-STUDIO-PREVIEW.md) and [integration boundary](orqevia_backend/INTELLIGENCE-INTEGRATION-BOUNDARY.md). The existing [independent container workflow](../.github/workflows/studio-independent-acceptance.yml) provisions disposable PostgreSQL, restricted database roles, verifies the pinned canonical compiler, tests migrations and owner isolation, rehearses recovery and runs a loopback Gunicorn TLS entry point. Latest observed successful historical Studio workflow: [PR #553 run](https://github.com/AndrewLamSingapore/orqevia/actions/runs/47957266465). Fresh exact-head qualification is required.

## Staging and promotion gates

- [ ] Exact-head container acceptance, source integrity and general CI pass.
- [ ] Dedicated authorized private host with no externally reachable synthetic profile; unique secret (minimum 50 characters), separate PostgreSQL database and migration/runtime roles, no shared credentials. Keep secrets in the host secret store; never in source, logs or chat.
- [ ] Trusted HTTPS, authenticated synthetic account, cross-account and anonymous denial, explicit host allowlist, secure cookies, browser/mobile verification; capture redacted dated receipts.
- [ ] Repeat backup/restore and runtime role restrictions on the intended host; verify rollback and preserve existing services. No production data.
- [ ] Before any external staging/customer exposure, independently qualify real identity/recovery, rate limits, retention, operational telemetry, hosting suitability and secret management; separately approve customer cutover.

No infrastructure, credentials, billing, external database, production settings or public runtime authority are changed by this documentation. A successful isolated CI run is not persistent private-host staging or public production acceptance.
