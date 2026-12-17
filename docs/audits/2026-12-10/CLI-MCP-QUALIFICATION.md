# CLI and MCP qualification — staged engineering, 10 December 2026

Baseline: 26990d0d1ebd3b8f899fdd4987803935044639a7. Source candidate only.
No host installation, credential access, provider request, service restart,
new permission, or live certification is implied.

## Phase 1 — local operator and review hardening

Keep the existing ORQEVIA Core, 21 identities, 29 responsibilities and F09
tool allowlist. The operations CLI defaults to observation; explicit start
remains available. Recovery volume discovery is scoped to the selected
Compose project and rejects ambiguous candidates. The advisory review
wrapper uses bounded relative file selection, refuses redirected ancestry,
requires HTTPS without redirects and respects local-only inference flags.
Selected file content still requires explicit data-classification review
before external transmission; filename exclusions are not a DLP system.
Synthetic tests use disposable files and dry-run only.

## Phase 2 — independent inventory on ABEX and DELL

Follow [the host discovery runbook](../2026-12-07/HOST-CLI-MCP-AUDIT.md).
Run its discovery script once on each actual host under normal operator
authority. There are 27 command-name candidates in that script, not a
verified installation count. Enumerate additional project-local commands
and MCP configurations privately using the observed client version.
Retain raw evidence locally; export sanitized receipts only.

For each CLI record: host identity, executable ownership and origin, exact
version, source revision, command scope, configuration status, authentication
category, benign test, duration, resource limits, outcome and evidence hash.
For each MCP server additionally record: owning client, safe server alias,
transport, protocol version, reviewed package or endpoint identity, tool
schema digest, scoped permissions, revocation procedure and observed test.
Never export raw configuration, credentials, session state or private URLs.

Status vocabulary: UNKNOWN, DISCOVERED, VERSION_VERIFIED, CONFIGURED,
CONNECTED, FUNCTIONALLY_TESTED, DENIED, RETIRED. Do not promote a state
without a dated receipt; do not infer local installations from ChatGPT tools.

## Phase 3 — controlled protocol qualification

F09 currently dispatches two internal tools. It is not proof of a general
external MCP transport. Reuse F09, ConnectorRegistry and existing ownership
contracts; do not create a competing coordinator. Before adding a transport,
inspect the actual installed clients and approved servers; choose the
protocol version and SDK based on compatibility and independently review
the dependency closure. First use a synthetic read-only server in an isolated
environment. Test initialization, capability negotiation, paginated tool
discovery, schema and output validation, cancellation, timeouts, connection
loss, stale schema, revoked authority and untrusted tool results. Deny
unknown operations. No generic shell or blanket agent permission is granted.

### Off-host SDK interoperability candidate

The [official Python SDK v2.3.0](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.3.0)
supports the 2026-07-28 stateless protocol and the legacy initialization
handshake. The opt-in [stdio qualification probe](qualify_mcp_stdio.py)
checks both modes against a fixed synthetic read-only tool in a subprocess.
It accepts no arbitrary executable, endpoint, credential or tool argument.

Run only in a disposable off-host Python environment with the hash-pinned Linux Python 3.12 SDK dependency closure captured from
run 49817608735. This is an observed lock, not a completed vulnerability audit. The candidate requires exactly
`mcp==2.3.0`; do not install it in the production environment or change
the existing runtime lock for this experiment. Execute
`python docs/audits/2026-12-10/qualify_mcp_stdio.py` in that environment.
A successful output establishes only SDK-to-SDK synthetic stdio negotiation,
listing and invocation. Record the environment lock, source revision and
actual exit status. It does not qualify external servers, ORQEVIA dispatch,
permissions, cancellation, timeout recovery, or physical hosts. Those require
separate evidence. No automatic installation or live network connection is
part of the probe.

### External provider triage

The synthetic probe passed on [run 49817608735](https://github.com/AndrewLamSingapore/orqevia/actions/runs/49817608735).
The separate remote discovery probe passed on [run 49818201922](https://github.com/AndrewLamSingapore/orqevia/actions/runs/49818201922), observing three tools at Microsoft Learn's official public endpoint. The next candidate pins that catalog digest and permits only one fixed public documentation search, validates its argument schema, and records a bounded result digest. No private project data or account credentials are sent. This is not ORQEVIA runtime authorization evidence. The workflow queries OSV for known advisories against all 28 locked package versions before installing the SDK; any finding blocks the candidate. An empty advisory result is not proof of absence of vulnerabilities.

| Provider | Official reference | Disposition |
| --- | --- | --- |
| Microsoft Learn | https://learn.microsoft.com/training/support/mcp | Public catalog discovery passed; fixed read-only search candidate |
| GitHub | https://docs.github.com/en/copilot/how-tos/copilot-in-your-ide/customize-copilot/extend-copilot-with-tools-and-context/set-up-the-github-mcp-server | Observed HTTP 401 with authentication challenge; existing repository connector not ORQEVIA proof |
| Vercel | https://vercel.com/docs/agent-resources/vercel-mcp | Public catalog not verified; diagnose HTTP boundary. OAuth requires a supported or CIMD client and explicit consent |
| Supabase | https://supabase.com/docs/guides/ai-tools/mcp | Observed HTTP 401 with authentication challenge; scoped nonproduction project and read-only mode before functional qualification |
| Context7 | https://context7.com/docs/installation | Compare with Microsoft Learn and existing documentation access; scoped authentication as required |
| Hugging Face | https://huggingface.co/docs/hub/agents-mcp | Assess model research need before authentication |
| Playwright | https://github.com/microsoft/playwright-mcp | Prefer existing browser qualification; add only distinct capability |
| Neon, Google Drive, Higgsfield, security scanning, search | Existing service capabilities require separate inventory | No direct MCP endpoint or ORQEVIA grant asserted |

[Run 49819313056](https://github.com/AndrewLamSingapore/orqevia/actions/runs/49819313056) confirmed a successful public Microsoft Learn search, zero OSV findings for the 28-package lock, and HTTP 401 authentication challenges at GitHub and Supabase. Vercel catalog discovery was not verified (SDK ExceptionGroup); a bounded HTTP preflight now distinguishes authentication denial from other transport failures. See the [official Vercel client requirements](https://vercel.com/docs/agent-resources/vercel-mcp). No authenticated operation was tested.

The next isolated dispatch probe reuses the actual ConnectorRegistry, SinkGuard, canonical registry loader and ActionLedger. It copies the canonical registry into temporary storage and adds a fixture-only Microsoft Learn eligibility to Evidence Agent a07; it does not edit the canonical registry. Other agents, direct dispatch, stale version, unapproved query and unapproved task must be denied before the single live public search. The resulting action records must be persisted and their hash chain checked. The test's actor and task are trusted fixture identities, not authenticated production principals. This does not activate the connector, change F09, or grant production authority.

No provider is admitted to F09 by this document. Do not install redundant
servers or copy ChatGPT connector tokens into ORQEVIA. ABEX and DELL remain
outside this off-host experiment.

## Phase 4 — completion criteria

- Each discovered CLI and MCP server has a distinct, evidence-bound disposition.
- All 138 scripts in the dated source inventory are classified individually,
  then reconciled against the current source revision and additional scripts.
- Production open-access state is independently observed; retain existing
  authenticated boundaries and never modify live access as part of discovery.
- Privileged Docker, update, storage, signing and cloud paths have independent
  safety and recovery acceptance; remaining changes require their owning tests.
- Each of 21 agents is assessed against its actual role and separately
  authorized tools, not an all-tools grant.
- Source, test, merge, deployment and physical-host evidence remain distinct.
- No paid operations, credential changes, new production services, retired
  integrations, or destructive host changes are authorized by this runbook.

Remaining work: host receipts, complete per-script review, verified image
provenance and rollback, process timeout qualification, approved MCP server
and transport selection, independent adversarial and runtime acceptance.


## Phase 2 inventory and source retirement — 10 December 2026

The [baseline script register](cli-script-qualification-register.csv) accounts
for 138 paths with their dated blob hashes and proposed review gates. The
[canonical delta](cli-script-source-delta.csv) identifies eight additions and
11 modifications between the 7 December baseline and 26990d0. Expected
canonical script count: 146, subject to full current-tree verification.

Remove the following obsolete executable entrypoints from the candidate tree
at the Owner's direction:

- scripts/ENABLE_PUBLIC_TRACE.cmd and scripts/enable-public-trace.ps1:
  superseded activation path aimed at retired PRIME image/service names;
  not part of the current authenticated ORQEVIA operating path.
- scripts/RUN_GOVERNED_DEMO.cmd and scripts/run-governed-demo.ps1:
  superseded demo which could generate a local token, start services and
  depend on legacy public trace acceptance. Retain the current disposable
  public execution lab and independent routing regression tests.

These are source retirements, not host deletions. Original bytes are recoverable
from Git history at the baseline revision. Existing deployment and trace
configuration, runtime code, historical evidence, models, backups, and
credentials remain unchanged. Update affected tests to prevent reintroduction
of the retired entrypoints. No claim of successful test execution or host
retirement is made until actual receipts exist.

Remaining expected candidate script count: 142, based on the observed delta
and four removals. Do not infer unnecessary status from filenames, old names,
or low reference counts; inspect dependencies and host use before further
removal. Never prune Docker, delete private data, or revoke credentials based
only on this inventory.


## Phase 3 — retire superseded endpoint benchmark

Remove `benchmarks/run_endpoint.py` from candidate source. Its direct legacy
cognitive HTTP routes are not mounted by the canonical production/direct
entrypoints; it also accepted a bearer token on the command line and wrote
benchmark memory/events. The current release acceptance and off-host workflows
use `benchmarks/run_production_entrypoint.py`, a bounded disposable deterministic
objective/artifact benchmark. The old v1/v2 case data and generator remain
available as historical benchmark evidence. The retirement is not a claim
that the current benchmark measures all of the old benchmark's dimensions.

Align the release-acceptance workflow with the current 307 console redirect
instead of the retired HTML identity, and remove obsolete registry-enablement
flags from its two disposable launches. Preserve same-origin checks, artifact
persistence, the 50-case current benchmark, and all unrelated CI jobs.
The additional removal is outside `scripts/`; the expected candidate count
within `scripts/` remains 142. Five executable files are retired in total.
No production mutation or runtime deletion is implied. Current test and
deployment acceptance remain pending.

## Inbound ORQEVIA synthetic execution candidate

Use the same pinned disposable SDK environment and run `python -I docs/audits/2026-12-10/qualify_mcp_stdio.py --execution-probe`. The sole exposed tool wraps `scripts.public_execution_lab.execute`; the client independently verifies the returned receipt, checks its observation against the expected calculation, rejects tampering, and tests invalid inputs, unknown tool denial and subsequent recovery in both negotiated modes. The server ledger check is reported by the server. The receipt remains unsigned and PARTIAL. CI evidence is required before any pass claim. This is a local stdio fixture, not an authenticated remote service, private mission dispatcher, ChatGPT connection, or Skydive integration. No runtime dependencies or permissions change.

## Loopback Streamable HTTP candidate

Run `python -I docs/audits/2026-12-10/qualify_mcp_stdio.py --http-probe` in the existing pinned disposable environment. It binds an ephemeral IPv4 loopback socket, uses the same MCP tool factory and client qualification as stdio, checks hostile Host and Origin rejection, and shuts down the listener. Both protocol modes must pass. The client and listener are logically separate but share a process in this fixture; the existing stdio probe retains subprocess coverage. This tests actual loopback TCP HTTP only, not TLS, authentication, external reachability, production resource bounds or native ChatGPT/Skydive interoperability. No deployment or runtime dependency change.

## Scoped loopback authentication candidate

The existing interface node and isolated MCP fixture share the same bearer digest and bounded scope predicates (`app/interface_client_checks.py`). The fixture generates one short-lived synthetic credential in memory; it never reads production configuration, inherits open-access authority, or accesses private data. Every HTTP request is checked before dispatch. Run `python -I docs/audits/2026-12-10/qualify_mcp_stdio.py --authenticated-http-probe` in the pinned disposable environment. Tests reject missing/wrong credentials, unknown clients, expired or missing expiry, absent scope and revoked policy, and reuse the existing result/receipt and Host/Origin checks. This is HTTP on loopback only, not TLS, OAuth, multi-tenant session binding, in-flight cancellation or production authorization. Existing thin-client local compatibility is preserved; no new production MCP route is mounted. CI results required before pass claims.

## Bounded authenticated ingress candidate

The existing authenticated loopback probe now bounds each HTTP body to 16 KiB (including streamed bodies), body-read time to three seconds, active requests to four per synthetic client, and a fixed 64-request/60-second per-client window. These are deliberately small fixture parameters, not production capacity recommendations. Tests exercise declared and chunked oversize rejection, slow-body timeout, concurrent partial requests, reservation recovery after disconnect, full quota exhaustion and subsequent successful MCP execution by a separate principal. Authorization is rechecked after body ingestion. The limits apply to the isolated single-event-loop test listener only; this is not distributed resource admission, production session ownership, mission replay protection or a TLS/OAuth deployment. No new service or runtime dependency. CI must pass before claiming qualification.

## Authenticated session ownership candidate

The bounded loopback fixture binds SDK-issued MCP session IDs to the authenticated fixture principal and credential digest. It denies unknown or foreign sessions before dispatch, rejects duplicate session headers, removes successful DELETE bindings and bounds the in-memory catalog. Tests initialize a legacy session, deny foreign POST/GET/DELETE and credential rotation reuse, verify owner recovery, and deny reuse after termination. This is a disposable, single-process session ownership test, not production session storage, distributed limits, OAuth or durable mission idempotency. No private runtime or new dependency. CI qualification required.

## Durable mission replay contract qualification candidate

Future MCP mission tools must delegate objective submission to the existing guarded interface contract (`app/interface_contract.py` and `app/interface_node.py`), preserving the authenticated principal and a caller-stable idempotency key. Do not create an MCP-specific mission store or auto-replay ambiguous dispatch. The existing interface tests are extended with concurrent retry while a reservation is pending, modified-payload conflict, reconnect after durable objective creation, per-principal key isolation, and a simulated dispatch failure followed by reconciliation-required denial and credential revocation. These tests use disposable ASGI clients and the actual reservation database with a fixture dispatch; they do not prove MCP wire-to-mission integration, process restart, real model execution, TLS or OAuth. CI qualification required.

## Restricted canonical mission wire candidate

The opt-in `qualify_mcp_mission.py` uses the pinned isolated SDK server over actual stdio JSON-RPC and a test-only inherited socketpair to a separate canonical runtime environment. Its sole tool accepts bounded text and an idempotency key. The backend binds a synthetic principal outside tool arguments, checks explicit local-only zero-cost mission and submission scopes, and forwards a fixed SHA-256 objective through the existing guarded interface. Unlike earlier calculation fixtures, this executes the actual canonical deterministic dispatch and Artifact Factory, with no mocked result. The probe requires one durable task, zero model calls, same task on MCP subprocess restart, modified replay denial, invalid input denial, independent artifact and result hash checks, cross-client task/artifact denial, and revoked replay denial. The ASGI backend uses a disposable HTTPS-scheme TestClient, not a TLS socket. No production route, runtime dependency, OAuth, generalized mission authority or backend process-restart claim. Qualification is pending CI.

## Observed qualification — 17 December 2026

[PR #982](https://github.com/AndrewLamSingapore/orqevia/pull/982), reviewed head `0fa3957d3b882078ff669794d77c738547c5f5ca`, passed all four workflows. [Isolated MCP qualification run 50049406100](https://github.com/AndrewLamSingapore/orqevia/actions/runs/50049406100) directly recorded `ISOLATED_MCP_WIRE_CANONICAL_DETERMINISTIC_MISSION`: protocol 2025-11-25, one mission, zero model calls, successful MCP subprocess restart replay, modified replay and invalid input denial, artifact digest and independent result verification, foreign access and revoked replay denial; `production: false`. The same run recorded both batch-calculation protocol modes (800 / 70 → 12 batches, 40 unused capacity units), unsigned receipt integrity and tamper rejection, loopback HTTP, scoped fixture authentication, ingress limits and session isolation. This supersedes the pending CI statement above for that reviewed revision only. No general production transport, authenticated external provider, host deployment or commercial outcome is qualified. To reproduce, use the exact workflow's separate disposable Python environments and pinned SDK lock; the recorded CI run is the canonical setup and evidence path.
