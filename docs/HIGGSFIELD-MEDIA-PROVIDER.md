# Higgsfield historical recovery and discovery

New external-provider execution is retired. No setting, prior acceptance receipt,
owner role, or legacy approval token enables new estimates, uploads or generation.
The original integration and acceptance history remain in Git and in existing
signed receipts; this page describes the current boundary.

## Current API

All routes require existing owner authorization.

| Method | Route | Behavior |
|---|---|---|
| GET | `/media/v1/health` | Reports execution disabled; historical evidence and credential binding are separate |
| GET | `/media/v1/catalog` | Read-only allowlisted CLI discovery or digest-checked host snapshot |
| POST | `/media/v1/estimate` | 410 — retired |
| POST | `/media/v1/jobs` | 410 — retired |
| GET | `/media/v1/jobs/{request_id}` | Retrieve an existing owner-scoped job when historical recovery is enabled |
| POST | `/media/v1/jobs/{request_id}/cancel` | Cancel an existing owner-scoped queued job when historical recovery is enabled |

The two retired operator commands `Run-HiggsfieldAcceptance.py` and
`Verify-HiggsfieldCredential.py` exit nonzero before accessing credentials,
making requests, or writing receipts. Do not run historical acceptance commands
from older revisions.

## Recovery configuration

The portable defaults deliberately fail closed:

```dotenv
ORQEVIA_HIGGSFIELD_ENABLED=0
ORQEVIA_HIGGSFIELD_API_KEY_FILE=./deploy/unconfigured-higgsfield-key
ORQEVIA_HIGGSFIELD_CATALOG_DIR=./deploy/unconfigured-media-inputs
ORQEVIA_HIGGSFIELD_API_KEY_REF=file:HIGGSFIELD_API_KEY
ORQEVIA_MEDIA_DB=/data/media-jobs.db
```

The legacy enabled flag controls existing-job status/cancellation only, not new
execution. Use an authorized fixed-path, read-only Docker secret for recovery;
never print or embed the key. Preserve the original media SQLite database and
its owner scope, request identity, status and submission provenance.

Host catalog publication remains read-only and digest-checked. The existing
`Publish-HiggsfieldCatalog.py` and `Publish-HiggsfieldCatalog.ps1` scripts
do not generate media. The legacy generation acceptance publisher only
verifies and publishes supplied existing evidence; it must never relabel an
old receipt as a new execution.

## Evidence

Historical validation and generation receipts retain their original schema,
digest, credential fingerprint, source-contract binding and stored job
provenance. A matching receipt is historical evidence, not current
execution readiness, quota entitlement, or permission to run a paid job.
The health endpoint always reports `rest_execution_ready: false` and
`evidence_scope: HISTORICAL_ONLY`. Existing receipt files must not be rewritten
to satisfy a newer contract.

## Qualification

```sh
python -B -m pytest -q tests/test_media_generation.py tests/test_higgsfield_media.py tests/test_higgsfield_file_secret.py
```

Tests use disposable local databases and mock transports; they do not perform
provider execution. No private-host activation or paid request is required.
