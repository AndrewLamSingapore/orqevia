# Portable cloud candidate — source only

This candidate reuses the existing production entrypoint, no additional application service, dependency, model or database engine. It is a disposable, single-writer, isolated Linux container, not the public gateway or a production cutover. It must not mount existing estate volumes or receive real credentials. This integration candidate uses the single pinned Amazon Linux 2023 Dockerfile and its non-root UID 1001. The canary enables the existing optional PostgreSQL binary adapter only to verify import compatibility on both native architectures; queue persistence remains SQLite. The previous Debian/Alpine diagnostic recipes remain in Git history, not competing maintained build paths. No installed host has been changed. Existing installations using implicit Windows Higgsfield locations must set their actual protected paths explicitly before a future qualified cutover. Disabled-provider placeholders are deliberately empty/non-secret.

## Qualification on an authorized disposable Linux Docker host

From the candidate checkout, with Docker Compose available, set a random disposable ORQEVIA_SPINE_TOKEN and the exact source revision; then:

    export ORQEVIA_SPINE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
    export ORQEVIA_RUNTIME_REVISION="$(git rev-parse HEAD)"
    docker compose -f docker-compose.cloud-canary.yml config --quiet
    docker compose -f docker-compose.cloud-canary.yml up --build --wait
    docker compose -f docker-compose.cloud-canary.yml exec -T backend python -c 'import os,urllib.request; assert os.getuid()==1001; assert urllib.request.urlopen("http://127.0.0.1:8000/health",timeout=5).status==200'
    docker compose -f docker-compose.cloud-canary.yml exec -T backend python -c 'from pathlib import Path; Path("/data/canary-restart-fixture").write_text("synthetic")'
    docker compose -f docker-compose.cloud-canary.yml restart backend
    docker compose -f docker-compose.cloud-canary.yml up --wait
    docker compose -f docker-compose.cloud-canary.yml exec -T backend python -c 'from pathlib import Path; assert Path("/data/canary-restart-fixture").read_text()=="synthetic"'
    docker compose -f docker-compose.cloud-canary.yml down

Record exact image digest, container UID, network isolation, liveness and restart results, then independently qualify deterministic execution with existing evidence lab tests. Do not treat the synthetic marker as a database backup/restore test. Do not delete volumes by default. The build may retrieve pinned dependencies; runtime networking is disabled. No cloud account provisioning, provider inference, service exposure or private data movement is authorized by this source.

## Remaining gates

- Verify startup without Ollama, no hidden network/host requirements, fresh data directory permissions and application-specific writable paths; fail the candidate if these are not satisfied.
- Consolidated PR #799 removes the retired Windows-bound HTTP bootstrap and deduplicates model initialization; integrate only after qualification, do not duplicate the deletion here.
- PR #800 covers selected inference pathways; unresolved compatibility/receipt recovery must be qualified separately. Preserve uncertain reservations.
- Single-writer SQLite is intentional here. Prefer remote clients and stateless executors communicating with one authenticated coordinator, not distributed database writers. PostgreSQL is a separate optional path only if multi-writer operation is actually required; existing quota/knowledge adapters are not a distributed compute queue. No shared SQLite across hosts. Verify authenticated transport, request-specific fencing, idempotency, terminal receipts, failover and restoration before expanding deployment.
- Qualify the actual host reboot, production-equivalent recovery and rollback, access controls, resource limits, cost and regional requirements in a separate authorized deployment. No claim of cloud production readiness is made.

## Canonical service qualification

The CI workflow now uses the actual running service queue in its uniquely named, disposable volume. It installs an explicit background pause before sending synthetic HTTP requests, verifies absent/wrong credentials and local-only cloud rejection, checks concurrent identical submissions and conflicting replay, and verifies zero execution attempts before and after restart. It then makes a separate SQLite backup, checks integrity and foreign keys, and replaces the service container using the restored database. Authenticated HTTP retrieval, exact replay, conflicting replay denial and a fresh synthetic write verify that the replacement uses the restored queue, while the original synthetic database remains available and does not receive the new identity. All requests stay on container loopback; this is not independent-host transport or production recovery evidence. No provider credentials or additional runtime dependencies are needed. Fresh exact-revision CI is required for the consolidated image and this test. The replacement uses a separate disposable data volume with the normal /data/compute-queue.db filename, so existing status and telemetry readers retain their canonical path. Only the synthetic backup and its fixture identity are transferred, not the entire service state; this does not configure production storage.

## Candidate model-store isolation — source contract only

The optional cloud inference/model-check profiles now require a dedicated, pre-populated model volume mounted read-only with copy-up disabled. The local-only initializer checks model presence; it cannot populate the store during inference. Prepare the volume, including any runtime-required identity files, separately while no inference service uses it. Do not attach the owner estate or remount its volumes. Before accepting this candidate, verify actual Ollama startup and inference on a disposable host with the pinned runtime and model manifests, demonstrate that model-management writes are denied, and verify that no other container or host process can write the same volume throughout the authorized request. Inventory observations alone do not establish immutable per-request model identity. Any model update requires stopping admission, settling outstanding requests, preparing and verifying a separate model store, and qualifying restart and rollback. The existing model-free canary and resolved Compose checks do not demonstrate actual Ollama compatibility, model immutability, or trusted shared inference. Single-flight dispatch remains disabled; no production model-store change is authorized by this source contract.
