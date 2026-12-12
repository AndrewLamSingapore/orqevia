# Portable cloud candidate — source only

This candidate reuses the existing production entrypoint, no additional application service, dependency, model or database engine. It is a disposable, single-writer, isolated Linux container, not the public gateway or a production cutover. It must not mount existing estate volumes or receive real credentials. The installed runtime remains unchanged by default; the explicit cloud-runtime target is non-root. Existing installations using implicit Windows Higgsfield locations must set their actual protected paths explicitly before a future qualified cutover. Disabled-provider placeholders are deliberately empty/non-secret.

## Qualification on an authorized disposable Linux Docker host

From the candidate checkout, with Docker Compose available, set a random disposable ORQEVIA_SPINE_TOKEN and the exact source revision; then:

    export ORQEVIA_SPINE_TOKEN="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
    export ORQEVIA_RUNTIME_REVISION="$(git rev-parse HEAD)"
    docker compose -f docker-compose.cloud-canary.yml config --quiet
    docker compose -f docker-compose.cloud-canary.yml up --build --wait
    docker compose -f docker-compose.cloud-canary.yml exec -T backend python -c 'import os,urllib.request; assert os.getuid()==10001; assert urllib.request.urlopen("http://127.0.0.1:8000/health",timeout=5).status==200'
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
- Single-writer SQLite is intentional here; distributed admission must use the existing qualified PostgreSQL adapter/transaction semantics where applicable, not shared SQLite across nodes. Verify migration, concurrent claims, fencing, idempotency, failover and restoration before allowing multiple writers.
- Qualify the actual host reboot, production-equivalent recovery and rollback, access controls, resource limits, cost and regional requirements in a separate authorized deployment. No claim of cloud production readiness is made.
