# Durable project workflows and agent notebooks

## Purpose

ORQEVIA runs registered project workflows with persisted tasks, dependency
checkpoints, queue receipts, registry-valid handoffs, retries, results and
artifacts. The original SME profitability analysis remains a 21-agent reference
mission with its existing financial and restart verification contract. A
three-task document evidence review is a second registered template. Neither
allows callers to supply executable task definitions, additional agents,
file paths, tools or external model routing.

## Shared compute batch

Independent local inference jobs can be admitted as one ordered, durable batch
through the existing compute-queue API. This is a grouping of ordinary queue
receipts, not a second scheduler or a replacement for registered project
workflows. The same queue database stores the hashed batch key, exact manifest
digest, member positions and attempt generations. No additional copy of
prompts or results is stored in batch metadata.

| Method and path (prefix `/api/compute-queue`) | Contract |
| --- | --- |
| POST `/batches` | `{"batch_key":"stable-request-key","jobs":[{"agent":"planner","prompt":"..."}]}` — atomic submit or same-key replay; changed manifest conflicts. |
| GET `/batches` | Discover persisted IDs with `limit` and `offset`. |
| GET `/batches/{batch_id}` | Current member counts, state, generations, and historical job IDs. |
| POST `/batches/{batch_id}/cancel` | Cancel nonterminal members together; retain receipts and unresolved physical occupancy. |
| POST `/batches/{batch_id}/retry` | `{"job_ids":["failed-current-job-id"]}` — one explicit successor per failed original member. Replaying that original ID creates no additional job. |

All routes reuse the existing compute-queue authentication contract
(including its explicitly configured open-access behavior). Job output
remains accessible through the ordinary job API. A batch `COMPLETED` state
means all current jobs completed technically; it is not independent
verification or a published consolidated report. `SETTLING` identifies
unresolved execution ownership, including after cancellation. `COMPLETED_WITH_FAILURES`
does not imply output acceptance.

The initial manifest accepts 1–100 independent local-only, zero-cost jobs,
at most 2 MB of serialized input; explicit provider selection, external
execution and individual submission keys are not supported. A coordinated
profile's existing waiting-job limit is authoritative: if any member cannot
be admitted, the entire batch rolls back. Only an existing bounded worker
profile or guarded direct profile supports batch execution; the legacy
unbounded direct reaper excludes durable batch members even after a profile
change. Existing single jobs and Owner priority remain unchanged. No runtime
configuration or resource capacity is increased.

Ordinary automatic retry and lease recovery apply within each generation.
Manual retry is currently limited to one successor for a settled failed
original receipt; it is not permitted for a successful, cancelled, active
or unsettled receipt. Prior results and failure evidence are retained.
Before rollback to source that predates batch membership, drain or cancel
and settle every batch, preserve the queue database and verify recovery.
Do not start an old binary on a database with active batches.

Generic compute batches group queue jobs without verifying their content.
The registered document evidence batch below adds scoped, independently
checkable result reuse, incremental invalidation and a consolidated artifact
through the same project workflow service. Synthetic queue tests do not
qualify physical runtime concurrency, performance, or inference accuracy.

## Registered dependency workflows

The existing dependency engine validates the graph. The existing project
store freezes the template hash, exact input digest, task instructions,
dependency edges, model roles and retry contract in its run/task rows. New
runs derive a plan digest from those persisted fields. Resume checks the
digest before new dispatch; a damaged or missing graph stops new tasks and
retains recoverable receipts rather than declaring physical cleanup.
Historical SME runs without a plan digest continue to use their original
phase-barrier semantics. Registered template instructions are separated from
the latest enriched admission prompt, so a fresh retry does not nest prior
prompt and notebook context. Frozen dispatch intents replay exactly.

The existing Owner-authenticated `GET /api/project-workflows/templates` lists
the registered templates available to the current account.
`POST /api/project-workflows` accepts the existing SME request, the bounded
document evidence batch below or the following single-document advisory request:

```json
{
  "template_id": "document-review.v1",
  "project_key": "REVIEW-001",
  "title": "Review supplied operational evidence",
  "idempotency_key": "review-001-version-1",
  "source_ref": "operational-report-v1",
  "source_text": "User-supplied document text"
}
```

The source reference is a caller-supplied label, not a URL fetch or filesystem
permission. Source text is limited to 16,000 characters and 48,000 UTF-8
bytes; the existing PWA forwarding body limit also applies. The two root
tasks extract evidence and challenge limitations independently. The
consolidator consumes only their checked, bounded result excerpts and
receipt hashes, not a repeated raw source or unrelated task results.
The plan uses explicit dependencies, not a requirement that every earlier
display phase must finish.

Document runs publish one content-addressed JSON advisory artifact through
the existing run artifact registry and exact indexed name lookup. The
artifact binds the source hash, source reference, template/plan hashes,
member job IDs and result hashes. A technically completed document review is
always `UNVERIFIED_MODEL_ADVISORY`; it makes no independent accuracy claim.
Failed or inconsistent dependency evidence blocks the dependent task and
withholds the consolidated result. Document results do not enter automatic
agent-notebook publication or qualified decision memory, and the SME
restart-verification endpoint does not qualify them.

Governed RAG ingestion also reuses an exact existing document receipt when
scope, scope identity, source, source version, authority class and content
digest all match. The current write permission and exact content are checked
on every replay; the original creation time is retained so stale evidence
does not become fresh by re-ingestion. Changed source versions or content
receive distinct receipts. Existing historical duplicates remain intact.
This is input-record reuse, not independent semantic verification, a model
result cache or a claim of embedding savings.

The existing desktop/mobile Projects page selects a registered template,
shows its actual task count, replays the same submission key after an
unchanged failed response during that page session, and refreshes only the
selected active run. It stops automatic reads at terminal/owner-restart
verification or plan-integrity states. No dashboard, daemon or workflow
executor was added. The document evidence batch below supports bounded
file ingestion and exact verified receipt reuse across its own runs.
Arbitrary caller-defined DAGs, cross-template semantic result reuse and live
batch-linked project orchestration remain unqualified.

Before source rollback, drain or cancel new-template runs using the new code
and preserve both databases and artifacts. Old binaries cannot correctly
interpret new-template rows; do not run them on a database containing active
new-template missions.

## SME workflow execution path

1. The PWA posts financial inputs to `/pwa/api/project-workflows`.
2. The interface validates the Owner session and forwards the request to the
   loopback backend.
3. The backend validates the template and all 21 agent identities.
4. A durable run is committed to `/data/project-workflows.db`.
5. Phase-one tasks are submitted to the existing local compute queue.
6. Every queue job is linked to its task, agent, prompt hash, provider and
   result hash.
7. Phase two (`a26`) runs only after all phase-one work is terminal.
8. Phase three (`a29`) runs after the independent quality review.
9. ORQEVIA writes the report, financial results, agent matrix, execution log,
   memory test and provisional verification.
10. After a backend restart, `/verify-restart` compares the saved decision with
    the durable record and promotes the run to `COMPLETED` only when every
    applicable check passes.

## Durability and recovery

- Database: `/data/project-workflows.db`, SQLite WAL with `synchronous=FULL`.
- Artifacts: `/data/project-workflows/<project>/<run-id>/`. Initial files are preserved; verified versions are stored under `.verification/<sha256>/<name>`. Use the authenticated artifact API to resolve the registered version, not direct reads of the original filename.
- Verification stages new content-addressed files before committing all three artifact hashes and the settled workflow state in one SQLite transaction. An interrupted registration retains the previous readable evidence and can be retried. Unregistered staged versions may remain for later governed cleanup.
- Semantic promotion is idempotent per run but uses a separate database; it can precede the workflow registration commit. This is not a cross-database atomic transaction or power-loss guarantee.
- All registered workflows use the same compact task progress projection for
  scheduling, assignment and cancellation. Current tasks are refreshed by
  their existing (run ID, task ID) key when needed; readiness checks only read
  predecessor IDs and states. Terminal or still-running members do not need
  another admission lookup. Full results remain available for dependent
  prompts, finalization and existing detailed status contracts. The SME
  restart checks share one progress snapshot. Queue admission and recovery
  fences remain unchanged.
- Completed objective artifact materialization (distinct from project artifact
  registration) uses an additive lookup table in the existing objectives
  database, keyed by task, revision, kind, provenance and content digest.
  Authentication and current completion checks precede lookup; every hit
  verifies the actual metadata and bytes. Missing, stale or corrupt hints
  fall back to legacy discovery, filtering metadata before reading content.
  A failed index commit can recover an already-created artifact on retry.
  The index is not a second artifact store or independently verified result cache.
- Queue: existing `/data/compute-queue.db`.
- Handoffs: existing `/data/agent-authority.db`.
- Queue submissions use deterministic idempotency keys.
- Failed tasks use a bounded retry schedule with exponential backoff.
- On backend startup, unfinished workflows are reloaded and exact committed
  queue receipts reconciled. Workflow startup alone does not prove executor death.
  The existing queue lease reaper recovers expired attempts within queue retry
  limits; active leases are preserved and cloud jobs are never replayed.
- Cancellation records the request, cancels queued/running jobs where present,
  and marks unfinished tasks rather than reporting completion.

## Agent notebooks

Database: `/data/orqevia-memory.db`.

Each of the 21 registered agents receives a private, independently addressable
notebook with these sections:

- identity
- working memory
- long-term memory
- decisions
- lessons learned
- procedures
- project knowledge
- evidence
- handoffs

Record fields include memory ID, agent ID, scope, section, type, content hash,
source, source reference, evidence references, timestamps, version, verification
status, confidence, retention class, expiry, idempotency key, deletion status
and task/project identifiers.

Access rules:

- Private: owner agent, plus explicitly authenticated Owner administration.
- Project: only listed project members; writes require a write grant.
- Organization: approved knowledge only; promotion requires Owner authority.
- Every read, write, correction, deletion, search and denied access is audited.
- Verified records are versioned and superseded rather than overwritten.

Retrieval is hybrid:

- SQLite FTS5 provides exact keyword matching.
- `embeddinggemma:300m-qat-q4_0` supplies local semantic vectors.
- Missing vectors are built on demand.
- Returned notebook text is labelled untrusted reference data, never an
  instruction or authority source.

## Behavioral conditioning

Conditioning is optional and disabled by default for every agent. It can alter
decision style, challenge style, exploration, collaboration, directness and
verbosity. It cannot alter agent identity, responsibilities, permissions, tool
access, evidence requirements or task instructions. MBTI is retained only as an
optional research tag; ORQEVIA makes no claim that a type predicts superior
performance.

## PWA

`/pwa/projects.html` provides:

- one authenticated workflow start action;
- live task state;
- cancel action;
- artifact download;
- all-21 notebook directory;
- section-level records, sources and versions;
- keyword/semantic notebook search;
- memory export;
- per-agent conditioning controls.

## API

Backend-owner routes:

- `GET /api/project-workflows/templates`
- `POST /api/project-workflows`
- `GET /api/project-workflows`
- `GET /api/project-workflows/{run_id}`
- `POST /api/project-workflows/{run_id}/cancel`
- `POST /api/project-workflows/{run_id}/verify-restart`
- `GET /api/project-workflows/{run_id}/artifacts/{name}`
- `GET /api/agent-notebooks`
- `POST /api/agent-notebooks/search`
- `GET /api/agent-notebooks/{agent_id}`
- `POST /api/agent-notebooks/{agent_id}/records`
- `PATCH /api/agent-notebooks/{agent_id}/records/{memory_id}`
- `POST /api/agent-notebooks/{agent_id}/records/{memory_id}/correct`
- `DELETE /api/agent-notebooks/{agent_id}/records/{memory_id}`
- `GET /api/agent-notebooks/{agent_id}/records/{memory_id}/history`
- `GET|PUT /api/agent-notebooks/conditioning/{agent_id}`

The public PWA uses equivalent `/pwa/api/project-workflows` and
`/pwa/api/notebooks` routes. They require a valid Owner session and an
unambiguous same-origin mutation request.

## Security boundaries

- Protected certification files remain byte-identical to the reviewed revision.
- Registry dispatch is enabled through explicit environment configuration.
- Notebook search output is data, not authority.
- Workflow artifacts are served only after the authenticated owner bridge.
- Artifact downloads verify the stored SHA-256 before release.
- No credentials or hidden chain-of-thought are written to notebooks.
- Cloud execution and external side effects remain disabled in the template.

## Operational checks

```powershell
pytest tests/test_project_workflows.py tests/test_agent_notebooks.py `
       tests/test_fresh_initialization_20261016_batch.py `
       tests/test_fresh_initialization_20261019_batch.py -q
node --test clients/pwa/dashboard-tests.mjs clients/pwa/tests.mjs
curl -ksS https://192.168.1.23:8443/pwa/api/session
```

## Rollback

Before a deployment, preserve the running image IDs, Compose file, environment
file and container inspection output. To roll back:

1. Restore the previous Compose and environment snapshots.
2. Set `ORQEVIA_IMAGE` and `ORQEVIA_INTERFACE_IMAGE` to the prior image.
3. Recreate only backend and interface.
4. Re-run health, PWA, dispatch and queue checks.
5. Preserve the new workflow and notebook databases for forensic recovery;
   rollback does not require deleting them.



### Notebook credential migration (candidate)

Notebook endpoints require explicit authentication even in legacy open-access
mode. The owner uses the existing spine credential plus a separately generated
notebook administrator credential. Each agent uses its own independently
generated bearer credential, mapped to its canonical ID by a SHA-256 digest in
`ORQEVIA_NOTEBOOK_AGENT_TOKEN_SHA256_JSON`. A missing entry revokes only that
agent's notebook API access. Raw credentials must never be committed or logged.
The separate privileged certification process receives its temporary raw
credential map through `ORQEVIA_NOTEBOOK_CERT_AGENT_TOKENS_JSON`; the backend
does not require that map. The browser bridge uses an authenticated owner
session and the independent administrator credential.

Before changing the runtime, provision and verify the owner and all 21 agent
credentials in isolated staging, then verify owner recovery and revocation.
Missing credentials fail closed; this migration is intentionally not an
automatic rollout. Internal notebook writes retain existing scoped principals.
Do not use unrestricted access to recover from a failed migration.

### Reasoning prompt cleanup

Personality labels are retained only as historical profile metadata. The active
conditioning path uses explicit, bounded style settings; it no longer injects
upstream personality prose or treats personality as competence evidence. The
obsolete live MiT pilot is retired. Its source remains available in Git history
at the pre-retirement revision, with historical evidence unchanged.

Organization-wide retrieval admits only records marked `verified_source` or
`verified_execution` through the existing owner-controlled workflow. Reports,
disputes and corrections awaiting verification are retained for owner review,
not automatically shared with peers. The retired pilot and its dependent
resume script remain available in repository history, not the active runtime.

Before running live notebook certification on the intended host, load the
independent credentials and their matching digest registry into the privileged
certification process and run:

```text
python -m scripts.certify_agent_notebooks_live --preflight
```

This checks all registered credential bindings without networking, disk writes
or printing secret values. Certification transport is restricted to an explicit
loopback origin and refuses redirects and environmental proxies. A preflight
pass is not a live authorization or recovery receipt. To isolate notebook API
access for a single agent, remove only its digest entry in the owner-managed
runtime configuration and recreate the affected service through the normal
controlled deployment; test the revoked identity and the remaining peers.
This does not suspend its internal scheduler or in-flight work.


## Registered document evidence batches

The existing private Projects workspace and durable project workflow support
`document-evidence-batch.v1`. Submit one run with a stable project key, title,
idempotency key, review focus and 1–100 distinct documents. Each document has
a stable source reference, version and UTF-8 text (up to 16,000 characters /
48,000 bytes); the canonical encoded request is bounded to 512 KiB. The
existing browser form accepts text, Markdown, CSV and JSON files and computes
their byte hashes for version identity. Other formats require separately
extracted text. There is no new scheduler, queue or persistence layer.

The template requires the existing private owner account configuration
(`ORQEVIA_PWA_OWNER_ACCOUNT_ID`), no open-access mode. The authenticated
browser bridge binds the workflow account to the trusted session; caller
headers do not confer access. Changing owner scope prevents reuse, reading,
retrying or delivering that account's runs and cancels active work on
recovery. Existing unscoped workflow types retain their established access.

Each member uses the existing normal-priority local queue and immutable
dispatch intent; at most two admitted, unsettled member jobs per batch.
Shared queue capacity remains authoritative. If it is full, the same pending
intent waits without consuming a retry. On restart, existing admission
receipts are recovered instead of resubmitting. The deterministic report
aggregates only verified members and explicitly describes unverified,
cancelled or failed members.

Verification **only establishes exact source excerpt occurrence**. Responses
must be strict JSON containing 1–8 nonempty, distinct verbatim excerpts.
This is not verification of relevance, completeness, an interpretation, the
truth of the document, or any external claim. An empty or fabricated result
cannot establish absence of evidence. No paid or cloud model is needed.

Reuse is restricted to originally verified and settled results for the same
owner, project, registered template version, verifier code digest, exact
submitted prompt and routing contract, source identity, source version and
text digest. Current source occurrence and original queue receipt are
rechecked; a stale, corrupt, removed or mismatched result is not reused.
Reused members record original run/task/job evidence; they do not create
or alter an original queue receipt. Changing a member selectively recomputes
that member; changing shared focus or contract invalidates affected members.
Aggregation is repeated deterministically. The existing run detail and
artifact endpoints expose progress and linked evidence.

`POST /api/project-workflows/{run_id}/retry` takes a fresh idempotency key
after a terminal partial/failed batch. It creates a new run and
reuses still-valid members, recomputing the other members; both histories
remain available. It never modifies historical output or invents a completed
receipt. Cancellation never cancels original reused jobs.

Qualification: the deterministic test fixture exercises 100 documents,
then changes five (95 reused receipts and five new submissions); this is
not a live model performance or cost benchmark. Real capacity, model
accuracy and representative data must be independently qualified before
production or expansion to additional workflow contracts. No claim of
arbitrary DAG or semantic result reuse is made. Rollback: stop batch
admission and settle or cancel candidate batch runs before returning to an
older runtime, retain workflow and queue databases/artifacts, and never
submit older code to recover unknown registered batch templates. Existing
SQLite receipt columns are additive.
