# Independent cloud runtime candidate

This is a source candidate, not a deployed production environment. Follow the existing [cloud qualification](../labs/csd/infrastructure/CLOUD-QUALIFICATION.md) and [runtime manifest](../deploy/product-runtime-v1.json). No second coordinator, owner data replication, paid inference, or background resume is implied.

## Deployment contract

Use one approved dedicated Linux host and Docker Compose >= 2.24.4. Use a new project name, newly provisioned external data/model volumes (not the ABEX volumes), and a private environment file outside Git. Check the provider account/region, cost and host identity before deployment. Do not reuse an owner .env. Explicitly set a fresh token, pinned image digests, distinct cloud volume names, and candidate identity; no production credentials, external relay/probe destinations, or optional integration tokens. Use the disabled media placeholders. Configure private TLS and scoped PWA authorization before enabling the clients profile. Do not activate the tunnel profile for initial qualification.

The root Compose continues to preserve the normal host startup behavior. The cloud overlay removes the backend startup dependency on Ollama and model-init, makes inference opt-in, binds backend/interface ports to loopback and selects inert optional media/HF mounts. Optional external provider, relay and probe variables are cleared; this is not a network egress guarantee. It does not certify inference readiness. The candidate explicitly disables the private knowledge endpoint in both backend and interface until an independently qualified knowledge service is available; it must not fall back to the legacy host bridge. The model-check profile is explicit and checks pre-provisioned model weights without pulling them. An inference outage must be visible and model-dependent requests must fail honestly. The existing backend health endpoint checks basic configuration only.

From the repository root, with the private env file and a new project name:

    docker compose --env-file /private/cloud.env -p orqevia-cloud-candidate -f docker-compose.yml -f deploy/compose.cloud-candidate.yml config --quiet
    docker compose --env-file /private/cloud.env -p orqevia-cloud-candidate -f docker-compose.yml -f deploy/compose.cloud-candidate.yml up -d --no-deps backend

Verify the actual image revision and authenticated health; test deterministic execution and negative inference behavior without Ollama. Start the reviewed model service with `--profile inference up -d ollama` using the same Compose invocation, then run `--profile model-check run --rm model-init`. Verify model availability, quality, capacity and data policy separately. Enable the existing HTTPS interface only after identity, token, TLS and private network qualification. Keep paid providers disabled during this stage. A cloud-hosted model is independent of ABEX, not independent of its hosting provider.

## Persistence and recovery

Do not split the existing shared application volume until every interface/backend/coaching read/write path has been inventoried and a compatible API boundary is tested. A single authorized backend worker pool does not imply every database has only one writer. Source inspection confirms `app/pwa_sessions.py` creates and writes `pwa-sessions.db` via routes mounted in both production and interface entrypoints; `app/interface_node.py` opens `interface.db`, and `app/interface_contract.py` plus `app/pwa_sessions.py` create/read artifacts under the shared root. The coaching Compose also explicitly points at the same compute queue. These are actual coupling points, not permission to delete or split the stores. The existing job queue uses WAL, bounded busy timeouts and immediate transactions; a local attached filesystem supports serialized SQLite writes across processes. Keep one compute worker authority and exclude coaching from the initial cloud candidate. Keep the existing SQLite store on a locally attached persistent block filesystem; do not mount the same SQLite databases across cloud hosts, use shared NFS, or run active-active copies. No second scheduler. PostgreSQL support is currently scoped to intelligence; do not claim general state migration.

Use the existing backup tool with an explicit inventory of all active database paths relative to the data root; repeated basenames in separate directories are supported. Example only:

    python scripts/sqlite_backup.py backup /private/data --backup-dir /private/recovery/run-001 --database orqevia-spine.db --database orqevia-memory.db --verify-restores

Use the actual inventory, not only the example. Keep the output private; retain the manifest and backup hashes in protected storage. Online SQLite backup provides per-database consistency, not cross-database or artifact atomicity. For a coordinated migration, drain authorized work, stop all writers in an approved maintenance window, capture databases plus artifacts and admission state, verify each restore and encrypted off-host copy, then restore into new volumes. Do not overwrite the source. Verify job/evidence linkage, sessions, model inventory, file permissions and rollback. No live deletion or automatic resume.

## Acceptance (not yet passed)

1. Run `python -m pytest -q tests/test_cloud_candidate_compose.py` with a working Docker Compose CLI (a skip is not acceptance). Confirm the resolved candidate Compose configuration has no required Windows paths, no mandatory model-init startup edge, no owner volume or credential, and no open-access flag.
2. Run backend with no model service; test deterministic operations and bounded model failure; bring inference online and test all qualified model roles.
3. Test HTTPS anonymous denial, authorized session, owner scope and revocation.
4. Verify the real writer inventory, competing writes, restart recovery and no duplicate execution; test quiesced full restore to a different host including artifacts and pause state.
5. Verify ABEX and DELL are disconnected while the cloud candidate executes its scoped workload; record revision, evidence receipts and host identity.
6. Obtain the actual owner-authorized admission state; never infer it from historical pause records or clear it during deployment. A new environment must not run unrelated background producers.
7. Promote only after the existing cloud qualification gates and independently observed acceptance. No billing or account credentials are committed.
